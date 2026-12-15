# Uptone — Backend MVP

Backend FastAPI correspondant au catalogue d'outils `tool_definitions_v3.json` de ton dataset v1.2. Il fournit les opérations de brouillon, les 23 outils de l'agent, les confirmations explicites, les photos, les aperçus PDF et l'export PDF.

> **Statut :** MVP local exécutable et testable. Ce n'est pas encore une infrastructure de production multi-instance. Avant un lancement public, configure Supabase Auth, un stockage privé objet, sauvegardes, rate limiting, monitoring, suppression/expiration des fichiers et tests de charge.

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

## 3. Authentification Supabase

Dans `.env` :

```env
AUTH_MODE=supabase
SUPABASE_URL=https://YOUR_PROJECT.supabase.co
SUPABASE_JWKS_URL=https://YOUR_PROJECT.supabase.co/auth/v1/.well-known/jwks.json
SUPABASE_JWT_AUDIENCE=authenticated
```

Le client mobile transmet le JWT de session Supabase dans `Authorization: Bearer <access_token>`. Le backend vérifie la signature du JWT et utilise `sub` comme propriétaire. Une clé HS256 legacy peut être utilisée avec `SUPABASE_JWT_SECRET` si et seulement si ton projet Supabase utilise effectivement cette méthode de signature.

Ne mets jamais la clé `service_role` dans l'application mobile.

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

Toutes les routes `/v1` nécessitent une authentification. Toutes les ressources (CV, photos, aperçus, exports, analyses et propositions) sont filtrées par utilisateur.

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

## 9. Appel depuis React Native / Expo

Voir `examples/mobile_client.ts`. Le code présente :
- l'appel d'un outil;
- la création d'une confirmation utilisateur;
- l'import d'une photo depuis Expo ImagePicker;
- l'ouverture d'un PDF renvoyé par le backend.

L'agent IA ne doit pas appeler les outils directement depuis le téléphone avec une clé secrète de fournisseur LLM. Le modèle est appelé depuis un orchestrateur backend, qui contrôle la liste d'outils et leur exécution. `GET /v1/tools` expose à la fois les schémas canoniques, les objets OpenAI-compatible et les politiques. Pour la sélection photo Expo, installe `expo-image-picker`; le fichier mobile donne un gestionnaire de l'action `open_media_picker`.

## 10. Tests

```bash
pytest -q
```

Les tests couvrent l'authentification, le brouillon, un outil sensible, l'ajout d'expérience avec confirmation, l'upload photo, l'aperçu et l'export PDF, l'analyse d'offre et l'isolation des références.

## 11. Limites connues à traiter avant production

- Le stockage de fichiers est local au serveur. Remplacer par un bucket privé Supabase Storage ou S3 en production.
- SQLite convient au prototype mono-instance. `psycopg` est inclus pour connecter PostgreSQL avec `DATABASE_URL=postgresql+psycopg://...` en SaaS.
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
  auth.py                 # demo ou validation JWT Supabase
  config.py               # configuration et stockage
  cv_schema.py            # modèle de brouillon
  database.py             # SQLAlchemy
  main.py                 # endpoints FastAPI
  models.py               # tables
  pdf_renderer.py         # rendu PDF A4
  tool_service.py          # validation et exécution des 23 outils
  data/
    tool_definitions_v3.json
    tool_registry_policy.json
    candidate_cv.schema.json
examples/
  mobile_client.ts
tests/
  test_api.py
```
