# Uptone — Orchestrateur de l'agent de chat (design)

Date : 2026-12-16
Statut : approuvé pour implémentation (MVP)

## Intention

Relier le modèle fine-tuné Qwen3-4B (LoRA `uptone-tool-sft-v3`) au backend FastAPI existant
pour que l'application Android Kotlin puisse offrir un chat où l'agent construit, modifie
et exporte le CV en appelant les 23 outils déjà implémentés et validés côté serveur.

L'application (design et UI) n'est pas le sujet de ce document. Ici on définit l'orchestrateur
et le contrat HTTP consommé par l'application.

## Objectifs

- Une boucle agent fiable et bornée : message utilisateur → réponse texte OU appel d'outil
  validé → exécution backend → `<tool_response>` → réponse finale.
- Respect strict du format d'entraînement du modèle (voir ci-dessous) pour ne pas dégrader
  ses performances.
- Aucune exécution d'outil sensible sans confirmation explicite de l'utilisateur, matérialisée
  par une action en attente côté serveur (`pending_action`), liée au hash exact des arguments,
  à usage unique et expirante.
- Persistance des conversations et isolation par utilisateur (JWT Supabase, `sub`).
- Formatage des résultats d'outils en phrases françaises courtes, proche des réponses vues
  à l'entraînement (et non du JSON brut du backend).
- Fonctionne avec n'importe quel endpoint compatible OpenAI (vLLM + LoRA en dev/prod) et
  avec un serveur factice pour tester sans GPU.

## Non-objectifs (MVP)

- UI Android / design : porté par l'application Kotlin.
- Streaming token par token (SSE) : ajout ultérieur ; le contrat est prévu pour l'ajouter.
- Nouveaux outils ou modification des schémas : couverts par la v3 actuelle.
- Réentraînement du modèle : non nécessaire (parse 100 %, noms 100 %, no-call 100 %).
- Migrations Alembic, rate limiting, RLS : suivis séparément (voir audit).

## Contraintes

- Le modèle n'a pas appris le tool-calling natif (champ `tools`). Format appris :
  - message `system` = prompt système du dataset (variante principale, 408 caractères) ;
  - appel d'outil = message `assistant` contenant
    `<tool_call>\n{"name": "...", "arguments": {...}}\n</tool_call>` ;
  - résultat d'outil = message `user` contenant `<tool_response>\n...\n</tool_response>` ;
  - un seul appel d'outil par message assistant.
- Les arguments du modèle sont toujours revérifiés contre `tool_definitions_v3.json`.
- Les outils nécessitant une confirmation (politique `tool_registry_policy.json`, plus
  `update_cv_experience`) passent obligatoirement par `pending_action` + confirmation UI.
- Le backend reste le seul détenteur des droits ; l'application n'appelle jamais le modèle
  directement et ne détient aucune clé `service_role`.

## Approches examinées

1. **Orchestrateur dans le backend FastAPI (retenu)** : réutilise `tool_service`, la base et
   l'authentification existants ; l'application n'a qu'un interlocuteur. Modèle appelé
   derrière un endpoint compatible OpenAI.
2. Orchestrateur dans un service séparé : isole le GPU, mais double l'infra, l'auth et la
   latence pour un MVP. Envisageable plus tard si la charge le justifie.
3. Orchestrateur dans l'application Kotlin : écarté (clé modèle sur le téléphone,
   confirmations non fiables, impossible de garantir les règles métier).

## Architecture

```
Android Kotlin (Supabase Auth via supabase-kt)
   │  Authorization: Bearer <JWT Supabase>
   ▼
FastAPI (backend)
   ├─ auth.py          vérification JWT (JWKS)
   ├─ agent_prompt.py  prompt système, parsing <tool_call>, format <tool_response>
   ├─ model_client.py  client HTTP OpenAI-compatible (vLLM + LoRA)
   ├─ orchestrator.py  boucle agent, pending actions, persistance
   ├─ tool_service.py  validation + exécution des 23 outils (existant)
   └─ SQLAlchemy       SQLite (dev) / Postgres Supabase (prod)
```

### Boucle agent

`run_turn` (par message utilisateur) :

1. charge l'historique de la conversation (borné à `AGENT_MAX_HISTORY_MESSAGES`, coupé sur
   un message `user`).
2. construit les messages modèle : `system` (prompt dataset) + historique normalisé
   (`tool` → `user` avec `<tool_response>`).
3. appelle le modèle (température 0).
4. nettoie les tokens spéciaux, cherche `<tool_call>`.
   - absent → réponse finale : enregistrée et renvoyée.
   - présent mais illisible → message d'erreur dans `<tool_response>`, on redonne la main
     au modèle (borné par `AGENT_MAX_TOOL_ITERATIONS`).
   - outil inconnu / arguments invalides (schéma JSON) → erreur renvoyée au modèle, qui peut
     corriger ; aucune exécution.
   - outil à confirmation → création d'un `pending_action` (TTL 10 min) ; le tour s'arrête en
     `awaiting_confirmation` avec résumé lisible + arguments exacts.
   - outil sans confirmation → `execute_tool` (backend), résultat formaté en phrase courte,
     ajouté en `<tool_response>`, puis nouvel appel modèle.
5. au-delà du nombre d'itérations : réponse de repli, pas de boucle infinie.

### Résolution d'une confirmation

`POST /v1/chat/{conversation_id}/pending/{pending_action_id}/resolve` `{ "approve": bool }` :

- vérifie propriétaire, conversation, statut `pending`, expiration ;
- transition atomique `pending → approved|cancelled` (UPDATE conditionnel) : un double clic
  ne peut pas exécuter deux fois ;
- si approuvé : `create_confirmation` (confirmation backend liée au hash exact des arguments
  et à la ressource photo courante) puis `execute_tool` ; une erreur backend est renvoyée au
  modèle dans `<tool_response>` (il peut expliquer / corriger) ;
- si refusé : `<tool_response>L'utilisateur a annulé cette action...</tool_response>` ;
- reprend la boucle modèle et renvoie la réponse finale (ou une nouvelle confirmation).

### Formatage des résultats d'outils

Les réponses d'entraînement sont des phrases françaises courtes (ex. « Expérience confirmée
ajoutée. Référence backend : exp_ref_… »), pas du JSON. `format_tool_result(tool_name, result)`
produit ce type de phrase et inclut les références nécessaires à l'enchaînement
(`preview_ref`, `job_analysis_ref`, `tailoring_proposal_ref`, `export_id`, etc.).
Les réponses brutes des outils sont aussi renvoyées à l'application dans `tool_results`
(pour `client_action`, `preview_ref`, `export_id`).

### Données

Nouvelles tables (SQLAlchemy, compatibles SQLite et Postgres) :

- `conversations` : `id`, `user_id`, `title`, `created_at`, `updated_at`.
- `chat_messages` : `id` auto-incrément, `conversation_id`, `user_id`, `role`
  (`user|assistant|tool`), `content`, `tool_name`, `tool_arguments`, `created_at`.
- `pending_actions` : `id`, `user_id`, `conversation_id`, `tool_name`, `arguments`,
  `args_hash`, `summary`, `status` (`pending|approved|cancelled|expired`), `expires_at`,
  `created_at`, `resolved_at`.

En production : `DATABASE_URL` pointe vers Postgres Supabase ; les tables sont créées via
`create_all` pour le MVP (migrations Alembic à venir). RLS activée en défense en profondeur ;
l'application n'accède pas directement aux tables.

## Contrat API (pour l'application Kotlin)

Toutes les routes `/v1` exigent `Authorization: Bearer <JWT Supabase>`.

### `POST /v1/chat`

Requête :
```json
{ "message": "Ajoute mon stage...", "conversation_id": "conv_… (optionnel)" }
```

Réponse (complétée) :
```json
{
  "conversation_id": "conv_…",
  "status": "completed",
  "reply": "J'ai préparé l'ajout de votre expérience. Confirmez-vous ?",
  "pending_action": null,
  "tool_results": [ { "tool_name": "…", "arguments": {}, "result": {} } ],
  "client_actions": [ { "type": "open_media_picker", "source": "gallery", "purpose": "cv_profile_photo" } ]
}
```

Réponse (en attente de confirmation) :
```json
{
  "conversation_id": "conv_…",
  "status": "awaiting_confirmation",
  "reply": null,
  "pending_action": {
    "id": "pending_…",
    "tool_name": "add_cv_experience",
    "arguments": { "…": "…" },
    "summary": "Ajouter l'expérience « Stage en support informatique »…",
    "expires_at": "2026-12-16T12:00:00+00:00"
  },
  "tool_results": [],
  "client_actions": []
}
```

### `POST /v1/chat/{conversation_id}/pending/{pending_action_id}/resolve`

Requête : `{ "approve": true }` ou `{ "approve": false }`.
Même format de réponse que `/v1/chat` (y compris nouvelle confirmation éventuelle).
Codes : 404 (inconnu), 409 (déjà traité, expiré, changement de photo entre-temps), 401/403.

### `GET /v1/conversations`

Liste `{ "conversations": [ { "id", "title", "created_at", "updated_at" } ] }`.

### `GET /v1/conversations/{conversation_id}`

`{ "id", "title", "created_at", "messages": [ { "role", "content", "created_at" } ],
"pending_action": {...} | null }` — messages visibles uniquement (les appels d'outils et
réponses d'outils internes ne sont pas exposés).

## Authentification / sécurité

- Signup/login gérés par Supabase Auth (app Kotlin avec `supabase-kt`, email + mot de passe,
  vérification email, refresh, session chiffrée via Android Keystore, PKCE si OAuth).
- Le backend vérifie le JWT via JWKS (déjà en place), audience `authenticated`.
- Toutes les ressources (conversations, pending actions, brouillons, assets) sont filtrées
  par `user_id` issu du JWT.
- Aucune clé `service_role` côté application ; clé publishable uniquement.

## Configuration

`.env` :
```
MODEL_API_BASE=http://localhost:8001/v1
MODEL_API_KEY=
MODEL_NAME=uptone-tool-sft-v3
MODEL_TIMEOUT_SECONDS=90
MODEL_MAX_TOKENS=512
AGENT_MAX_TOOL_ITERATIONS=5
AGENT_MAX_HISTORY_MESSAGES=24
AGENT_PENDING_TTL_MINUTES=10
```

## Déploiement du modèle

- Dev/démo : vLLM sur Colab (GPU T4) exposant une API OpenAI-compatible avec LoRA
  (`--enable-lora --lora-modules uptone-tool-sft-v3=/chemin/adapter`).
- Prod : Modal / RunPod / endpoint GPU avec la même API ; seul `MODEL_API_BASE` change.
- Sans GPU : `scripts/mock_model_server.py` reproduit le contrat pour tester l'orchestrateur.

## Plan de tests

- Auth requise sur `/v1/chat`.
- Réponse texte simple + persistance + prompt système exact + ordre des messages.
- Outil non sensible : appel → exécution → `<tool_response>` → réponse finale.
- Outil sensible : `awaiting_confirmation`, brouillon inchangé avant confirmation, exécution
  après `resolve(approve=true)`, hash d'arguments respecté.
- Refus : brouillon inchangé, le modèle reçoit l'annulation.
- Arguments invalides / outil inconnu / appel illisible : erreur renvoyée au modèle, pas de
  crash, correction au tour suivant.
- Double résolution → 409 ; action expirée → 409 ; conversation isolée par utilisateur.
- `client_actions` exposées (demande photo).
- Tests existants du backend toujours verts.
