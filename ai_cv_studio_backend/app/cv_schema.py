import copy
from uuid import uuid4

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
