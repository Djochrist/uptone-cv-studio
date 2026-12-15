import copy
import json
from pathlib import Path
from uuid import uuid4

from jsonschema import Draft202012Validator

DEFAULT_SECTION_ORDER = [
    "professional_summary", "skills", "experience", "projects",
    "education", "certifications", "languages", "volunteering", "interests"
]
ALLOWED_TEMPLATES = {
    "classique", "colonne_titres", "barre_gauche", "barre_droite",
    "bandeau", "chronologie", "encadre", "lisere"
}
REMOVABLE_SECTIONS = {
    "professional_summary", "skills", "projects", "certifications",
    "languages", "volunteering", "interests"
}

def new_cv(cv_id=None):
    return {
        "schema_version": "1.0",
        "cv_id": cv_id or f"cv_{uuid4().hex}",
        "target_role": None,
        "language": "fr",
        "candidate_facts": {
            "full_name": None,
            "contact": {},
            "location": None,
            "headline": None
        },
        "experiences": [],
        "projects": [],
        "skills": [],
        "education": [],
        "certifications": [],
        "languages": [],
        "professional_summary": None,
        "template_id": "classique",
        "photo_asset_id": None,
        "section_order": copy.deepcopy(DEFAULT_SECTION_ORDER),
        "hidden_sections": [],
        "section_overrides": {},
        "confirmed_facts": [],
        "pending_suggestions": [],
        "tailoring_applied": [],
        "review_status": "draft"
    }

def touch(cv: dict, new_status="needs_candidate_review"):
    cv["review_status"] = new_status
    return cv


_SCHEMA_PATH = Path(__file__).parent / "data" / "candidate_cv.schema.json"
CANDIDATE_CV_SCHEMA = json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))
_CV_VALIDATOR = Draft202012Validator(CANDIDATE_CV_SCHEMA)


def validate_cv_content(cv: dict):
    """Retourne les erreurs de validation du CV complet (liste vide si valide)."""
    errors = sorted(
        _CV_VALIDATOR.iter_errors(cv),
        key=lambda error: (list(error.path), error.message),
    )
    return [
        {"path": list(error.path), "message": error.message}
        for error in errors
    ]
