# Uptone CV Studio

**Uptone** est un agent IA qui transforme une simple conversation en un CV professionnel, personnalisé et prêt à être téléchargé en PDF.

Ce dossier contient deux volets complémentaires :

- `ai_cv_studio_backend/` — API FastAPI (MVP) : brouillon CV, outils, confirmations, preview/export PDF.
- `ai_cv_studio_datas/` — datasets, schémas, contrats d’outils et artefacts de validation/entraînement (v1.1 + v1.2).

## Démarrage rapide (backend)

Voir `ai_cv_studio_backend/README.md` et `ai_cv_studio_backend/QUICKSTART_WINDOWS.md`.

Commandes typiques (depuis `ai_cv_studio_backend/`) :

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
uvicorn app.main:app --reload
```

## Dataset

Voir `ai_cv_studio_datas/README.md` et `ai_cv_studio_datas/README_V1_2.md`.

Validations utiles (depuis `ai_cv_studio_datas/`) :

```powershell
python tools/validate_v1_1.py
python data/tool_agent_v3/validate_tool_agent_v3.py
python tools/validate_dataset.py
```

Le corpus de référence couvre 5 000 CV anonymisés et 47 259 chunks RAG. Les PDF bruts restent dans `Cv_Dataset/` (privé, ignoré par Git) ; le backend expose la recherche RAG via `GET /v1/rag/search`.

## Audit

- Rapport d’audit : `docs/AUDIT_2026-12-15.md`
