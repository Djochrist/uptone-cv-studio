# Uptone — Backend MVP

Backend FastAPI correspondant au catalogue d'outils `tool_definitions_v3.json` de ton dataset v1.2. Il fournit les opérations de brouillon, les 23 outils de l'agent, les confirmations explicites, les photos, les aperçus PDF et l'export PDF.

> **Statut :** MVP exécutable et testé localement ; base Supabase PostgreSQL créée avec schéma et RLS. Ce n'est pas encore une infrastructure de production multi-instance. Avant un lancement public, terminer la configuration Supabase Auth (redirect URLs, protection des mots de passe compromis, SMTP), ajouter un stockage privé objet, des sauvegardes, du rate limiting, du monitoring, la suppression/expiration des fichiers et des tests de charge.

## 1. Prérequis

- Python 3.11 ou plus récent recommandé.
- `pip`.
- Pour le mode local : aucune clé externe nécessaire.

## 2. Installation locale

```bash
python -m venv .venv

# Windows PowerShell
.venv\Scripts\Activate.ps1

# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
```

Copie `.env.example` vers `.env`, puis lance :

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Ouvre :
- `http://localhost:8000/health`
- `http://localhost:8000/docs`

Authentification locale :
```http
Authorization: Bearer local-dev-token
```

Le mode `demo` est réservé au développement local. Il donne accès à un utilisateur de démonstration unique et ne doit jamais être exposé publiquement.

## 3. Authentification et base Supabase

Projet Supabase : `uptone-cv-studio` (`mzvpugqgarqgyeyqmkti`, région `eu-west-1`).

- URL : `https://mzvpugqgarqgyeyqmkti.supabase.co`
- JWKS : `https://mzvpugqgarqgyeyqmkti.supabase.co/auth/v1/.well-known/jwks.json` (signature ES256)
- Clé publiable client : `sb_publishable_KgNSBFVdQCIohFXYskN0oQ_4wqrkDJL` (à utiliser dans l'app Android ; ne jamais mettre la clé `service_role` dans l'application)

Schéma PostgreSQL appliqué par `supabase/migrations/20261216200005_uptone_core_schema.sql` : 12 tables, RLS activée sans politique et privilèges retirés à `anon`/`authenticated`. Seul le backend (via `DATABASE_URL`, rôle `postgres`) lit et écrit la base ; la Data API Supabase ne doit pas être utilisée pour ces tables.

Dans `.env` :

```env
AUTH_MODE=supabase
SUPABASE_URL=https://mzvpugqgarqgyeyqmkti.supabase.co
SUPABASE_JWKS_URL=https://mzvpugqgarqgyeyqmkti.supabase.co/auth/v1/.well-known/jwks.json
SUPABASE_JWT_AUDIENCE=authenticated
DATABASE_URL=postgresql+psycopg://postgres.mzvpugqgarqgyeyqmkti:[MOT_DE_PASSE_DB]@[HOST_POOLER]:5432/postgres?sslmode=require
```

Pour `DATABASE_URL`, copier la chaîne « Session pooler » (IPv4, port 5432) depuis le Dashboard Supabase → **Connect** (ou la connexion directe si le réseau supporte IPv6), remplacer `postgresql://` par `postgresql+psycopg://` et renseigner le mot de passe de la base. Le host du pooler ne se déduit pas de la région : le copier depuis le Dashboard. Ne jamais commiter `.env`.

Le client mobile transmet le JWT de session Supabase dans `Authorization: Bearer <access_token>`. Le backend vérifie la signature ES256 via JWKS, l'émetteur, l'audience et l'expiration, puis utilise `sub` comme propriétaire. Une clé HS256 legacy peut être utilisée avec `SUPABASE_JWT_SECRET` si et seulement si le projet utilise effectivement cette méthode de signature.

Authentification Supabase vérifiée : inscription email/mot de passe activée, confirmation d'email obligatoire, inscriptions anonymes désactivées. À faire dans le Dashboard :
- **Authentication → URL Configuration** : ajouter le deep link de confirmation de l'app Android (par exemple `uptonecvstudio://auth-callback`) aux Redirect URLs.
- Avant mise en production : activer la protection contre les mots de passe compromis, le CAPTCHA/rate limiting et un SMTP dédié (l'envoi d'emails par défaut est limité).

## 4. Routes principales

| Méthode | Route | Fonction |
|---|---|---|
| GET | `/health` | Vérifier l'état du service |
| GET | `/v1/tools` | Récupérer les 23 définitions et politiques |
| GET | `/v1/cv/draft` | Lire ou initialiser le brouillon courant |
| PATCH | `/v1/cv/draft` | Modifier des champs depuis l'éditeur mobile |
| POST | `/v1/confirmations` | Enregistrer une confirmation explicite depuis l'interface |
| POST | `/v1/tools/{tool_name}/execute` | Exécuter un outil validé |
| POST | `/v1/assets/photo` | Importer une photo |
| GET | `/v1/assets/{asset_id}` | Lire une photo appartenant à l'utilisateur |
| GET | `/v1/previews/{preview_ref}` | Lire l'aperçu PDF |
| POST | `/v1/previews/{preview_ref}/approve-export` | Confirmer depuis l'interface la dernière prévisualisation |
| GET | `/v1/exports/{export_id}` | Télécharger le PDF final |
| POST | `/v1/chat` | Envoyer un message à l'agent (crée ou poursuit une conversation) |
| POST | `/v1/chat/{conversation_id}/pending/{pending_id}/resolve` | Confirmer ou annuler une action en attente |
| GET | `/v1/conversations` | Lister les conversations de l'utilisateur |
| GET | `/v1/conversations/{conversation_id}` | Lire une conversation et son action en attente |

Toutes les routes `/v1` nécessitent une authentification. Toutes les ressources (CV, photos, aperçus, exports, analyses, propositions, conversations et actions en attente) sont filtrées par utilisateur.

## 5. Les 23 outils implémentés

### Profil et découverte
- `get_candidate_profile`
- `save_candidate_fact`
- `ask_experience_discovery_question`
- `ask_quality_evidence_question`
- `propose_cv_bullet`

### Expériences et projets
- `add_cv_experience`
- `update_cv_experience`
- `remove_cv_experience`
- `add_cv_project`
- `create_portfolio_action_plan`

### Édition du document
- `update_cv_section`
- `remove_cv_section`
- `set_cv_template`
- `reorder_cv_sections`

### Photo
- `request_profile_photo_upload`
- `attach_latest_profile_photo`
- `crop_profile_photo`
- `remove_profile_photo`

### Aperçu et export
- `preview_cv`
- `export_cv_pdf`

### Offre d'emploi
- `analyze_job_offer`
- `propose_cv_tailoring`
- `apply_cv_tailoring`

La recherche RAG n'est pas un outil du modèle : l'orchestrateur peut appeler `GET /v1/rag/search?q=...&profession=...&section=...` (BM25 lexical sur les chunks anonymisés) et transmettre les références au modèle comme inspiration de formulation, sans jamais en faire des faits du candidat.

## 6. Cycle de vie d'une action sensible

Le modèle ne peut pas prouver à lui seul que le candidat a confirmé une action. Le backend exige donc une confirmation créée par l'interface mobile, liée au nom de l'outil et au hash exact des arguments.

Exemple avec un ajout d'expérience :

1. L'agent prépare l'objet `arguments`.
2. L'application affiche les informations à confirmer.
3. Lorsque le candidat appuie sur « Confirmer », l'application appelle `POST /v1/confirmations` avec **le même** `tool_name` et **le même** objet `arguments`.
4. L'agent appelle `POST /v1/tools/add_cv_experience/execute` avec ces arguments.
5. Le backend consomme la confirmation, valide les arguments et écrit dans le CV.

```json
POST /v1/confirmations
{
  "tool_name": "add_cv_experience",
  "arguments": {
    "type": "academic_project",
    "title": "Application de gestion de bibliothèque",
    "context": "Projet réalisé dans le cadre d'un cours",
    "period": "2025",
    "personal_contribution": ["Conception de la base de données"],
    "tools_confirmed": ["PostgreSQL"],
    "outcomes_confirmed": [],
    "candidate_confirmed": true
  }
}
```

Après confirmation de l'utilisateur, transmettre exactement le même objet à `/v1/tools/add_cv_experience/execute`.

Les confirmations expirent après 10 minutes et sont consommées une seule fois. Les opérations destructrices ne modifient que le CV du propriétaire authentifié.

## 6.1 Orchestrateur de chat (agent)

Le backend héberge l'orchestrateur qui relie le modèle Qwen3-4B (`uptone-tool-sft-v3`) aux 23 outils. Le modèle est appelé derrière une API compatible OpenAI (vLLM + LoRA en local/Colab, ou tout hébergeur compatible). L'application mobile ne parle qu'au backend avec le JWT Supabase ; elle ne contient aucune clé modèle.

Le format d'inférence reproduit celui de l'entraînement : prompt système fixe sans schéma d'outil, appel d'outil `<tool_call>{"name": "...", "arguments": {...}}</tool_call>` dans le message assistant, résultat d'outil `<tool_response>...</tool_response>` dans un message `user`. Les arguments sont revalidés contre le JSON Schema avant toute exécution.

Boucle : message utilisateur → modèle → si appel d'outil : validation → exécution (ou création d'une action en attente) → résultat formaté en phrase courte → modèle → réponse finale. Elle est bornée par `AGENT_MAX_TOOL_ITERATIONS` (5 par défaut).

Un outil nécessitant une confirmation n'est jamais exécuté directement : `POST /v1/chat` renvoie `status="awaiting_confirmation"` et `pending_action`. L'application affiche le résumé et appelle `POST /v1/chat/{conversation_id}/pending/{pending_id}/resolve` avec `{"approve": true}` ou `{"approve": false}`. L'action est à usage unique, expire après `AGENT_PENDING_TTL_MINUTES` (10 min par défaut) et est liée au hash exact des arguments. En cas de refus, le brouillon n'est pas modifié.

Variables `.env` :

```env
MODEL_API_BASE=http://localhost:8001/v1
MODEL_API_KEY=
MODEL_NAME=uptone-tool-sft-v3
MODEL_TIMEOUT_SECONDS=90
MODEL_MAX_TOKENS=512
AGENT_MAX_TOOL_ITERATIONS=5
AGENT_MAX_HISTORY_MESSAGES=24
AGENT_PENDING_TTL_MINUTES=10
```

Avec vLLM + LoRA, `MODEL_API_BASE` pointe sur `http://<hôte>:8001/v1` et `MODEL_NAME` sur le nom du module LoRA exposé (`--enable-lora --lora-modules uptone-tool-sft-v3=/chemin/adapter`).

Sans GPU, lancer le serveur factice dans un second terminal :

```bash
python scripts/mock_model_server.py
```

Puis tester :

```bash
curl -X POST http://localhost:8000/v1/chat \
  -H "Authorization: Bearer local-dev-token" \
  -H "Content-Type: application/json" \
  -d '{"message": "Montre-moi mon CV"}'
```

Le serveur factice reconnaît « cv / profil / montre », « ajoute un stage » (déclenche une confirmation) et « photo » (renvoie une `client_action`).

## 7. Photo : flux mobile

1. L'agent appelle `request_profile_photo_upload`. Le résultat contient `client_action.type = open_media_picker`.
2. L'application ouvre sa galerie ou sa caméra.
3. L'application envoie le fichier à `POST /v1/assets/photo` en multipart/form-data.
4. Le backend vérifie le type réel du fichier, la taille et les dimensions, corrige l'orientation EXIF et réencode en JPEG.
5. Après confirmation dans l'interface, l'agent appelle `attach_latest_profile_photo`.
6. Le recadrage passe par `crop_profile_photo` après confirmation.

Le fichier source reste conservé quand la photo est retirée du CV. L'asset n'est jamais supprimé par `remove_profile_photo`.

## 8. Aperçu et export PDF

1. L'agent appelle `preview_cv`.
2. Le backend rend un PDF filigrané et enregistre `preview_ref` avec la version du brouillon et le modèle.
3. L'application montre l'aperçu.
4. Le candidat confirme l'export.
5. L'application appelle `/v1/previews/{preview_ref}/approve-export`.
6. L'agent appelle `export_cv_pdf` avec le `preview_ref` reçu et `confirmed_by_user: true`.
7. Le backend vérifie la confirmation, la propriété, l'expiration, le modèle et surtout que la version du brouillon n'a pas changé depuis l'aperçu.

Si le CV change après l'aperçu, l'export est refusé et un nouvel aperçu est nécessaire.

Les huit identifiants de modèles sont pris en charge avec des compositions distinctes inspirées du corpus de référence : classique, colonne de titres, barres latérales gauche/droite (contact/langues/certifications en panneau), bandeau supérieur, chronologie, encadré et liseré. Le moteur reste commun (ReportLab/Helvetica intégrée) ; l'éditeur drag-and-drop et le choix de polices restent des évolutions ultérieures.
- Avant `add_cv_experience`, l'agent doit demander et faire confirmer si l'activité est terminée ou toujours en cours. Le contrat v1.2 ne possède pas de champ `status`; le backend utilise les marqueurs de période (`en cours`, `à ce jour`, `present`, `current`) pour reconnaître une activité en cours, et considère sinon l'activité comme terminée après confirmation. Ne pas appeler l'outil si ce statut reste incertain.
- Le preset de recadrage `face_center` est un positionnement vertical heuristique, pas une détection biométrique du visage.

## 9. Client mobile Android (Kotlin)

L'application native Kotlin gère l'inscription et la connexion via Supabase Auth (URL et clé publiable ci-dessus), puis appelle l'API backend avec `Authorization: Bearer <access_token>`. Elle n'embarque aucune clé modèle ni clé `service_role`.

Parcours : inscription/connexion → chat avec menu latéral donnant accès au Studio (brouillon, photo, aperçu, export). Les actions sensibles passent par `pending_action` (résolution dans le chat) ou `POST /v1/confirmations` (confirmation depuis l'interface).

L'agent IA ne doit pas appeler les outils directement depuis le téléphone avec une clé secrète de fournisseur LLM. Le modèle est appelé depuis l'orchestrateur backend, qui contrôle la liste d'outils et leur exécution. `GET /v1/tools` expose à la fois les schémas canoniques, les objets OpenAI-compatible et les politiques. `examples/mobile_client.ts` reste un exemple historique du backend (React Native/Expo), non utilisé par l'app Kotlin.

## 10. Tests

```bash
pytest -q
```

Les tests couvrent l'authentification (dont la validation JWT Supabase ES256 via JWKS), le brouillon, un outil sensible, l'ajout d'expérience avec confirmation, l'upload photo, l'aperçu et l'export PDF, l'analyse d'offre, l'isolation des références, ainsi que l'orchestrateur de chat (format des messages, parsing `<tool_call>`, boucle d'outils, actions en attente, confirmations/annulations, erreurs renvoyées au modèle et conversations).

## 11. Limites connues à traiter avant production

- Le stockage de fichiers est local au serveur. Remplacer par un bucket privé Supabase Storage ou S3 en production.
- SQLite reste la base locale par défaut (tests et prototypage). La base Supabase PostgreSQL est créée avec le schéma et la RLS ; pour un déploiement multi-instance, utiliser `DATABASE_URL` avec le pooler et ajouter des migrations versionnées pour toute évolution du schéma.
- Le MVP gère un brouillon CV actif par utilisateur. Prévoir une table `cv_documents` avec plusieurs identifiants par utilisateur si l'application doit gérer plusieurs CV simultanés.
- Le mode demo n'est pas sécurisé pour Internet.
- Les événements d'audit sont enregistrés, mais une politique de rétention/export est à définir.
- Prévoir un nettoyage planifié des anciens aperçus et fichiers, une suppression complète de compte, des sauvegardes, des limites de débit et une journalisation sans données personnelles sensibles.
- L'analyse d'offre intégrée est une extraction heuristique simple; le modèle peut l'enrichir, mais doit s'appuyer sur le texte source et ne pas inventer d'exigences.
- Le moteur PDF couvre les huit gabarits du corpus (barres latérales, colonne de titres, bandeau, chronologie, encadré, liseré), mais doit encore être validé visuellement sur un jeu de CV réels avant commercialisation. Ce n'est pas un éditeur graphique drag-and-drop.
- Pour les gabarits `barre_gauche`/`barre_droite`, la photo est rendue dans le panneau latéral ; avec un autre gabarit, le placement `sidebar` retombe sur l'en-tête.
- La validation JSON Schema des outils ne remplace pas une validation métier ou une confirmation utilisateur.

## 12. Structure

```text
app/
  agent_prompt.py         # prompt système, parsing <tool_call>, formatage des résultats
  auth.py                 # demo ou validation JWT Supabase
  config.py               # configuration et stockage
  cv_schema.py            # modèle de brouillon
  database.py             # SQLAlchemy
  main.py                 # endpoints FastAPI
  model_client.py         # client HTTP compatible OpenAI vers le modèle
  models.py               # tables
  orchestrator.py         # boucle agent, conversations, actions en attente
  pdf_renderer.py         # rendu PDF A4
  tool_service.py          # validation et exécution des 23 outils
  data/
    tool_definitions_v3.json
    tool_registry_policy.json
    candidate_cv.schema.json
examples/
  mobile_client.ts
scripts/
  mock_model_server.py    # serveur modèle factice pour tester sans GPU
supabase/
  migrations/
    20261216200005_uptone_core_schema.sql  # schéma PostgreSQL + RLS
tests/
  test_agent_prompt.py
  test_api.py
  test_auth_supabase.py
  test_orchestrator.py
```
