import io
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)
AUTH = {"Authorization": "Bearer local-dev-token"}

def execute(name, args):
    return client.post(f"/v1/tools/{name}/execute", headers=AUTH, json={"arguments": args})

def confirm(name, args):
    return client.post("/v1/confirmations", headers=AUTH, json={"tool_name": name, "arguments": args})

def test_health_and_auth():
    assert client.get("/health").status_code == 200
    assert client.get("/v1/cv/draft").status_code == 401
    assert client.get("/v1/cv/draft", headers=AUTH).status_code == 200

def test_all_tool_definitions_are_present():
    response = client.get("/v1/tools", headers=AUTH)
    assert response.status_code == 200
    assert len(response.json()["tools"]) == 23

def test_sensitive_experience_requires_explicit_confirmation():
    args = {
        "type": "academic_project",
        "title": "Mini application de gestion",
        "context": "Projet réalisé pendant un cours",
        "period": "2025",
        "personal_contribution": ["Conception du schéma de données"],
        "tools_confirmed": ["PostgreSQL"],
        "outcomes_confirmed": ["Prototype fonctionnel"],
        "candidate_confirmed": True
    }
    response = execute("add_cv_experience", args)
    assert response.status_code == 409

    approval = confirm("add_cv_experience", args)
    assert approval.status_code == 200

    created = execute("add_cv_experience", args)
    assert created.status_code == 200
    assert created.json()["result"]["experience_ref"].startswith("exp_")

def test_photo_upload_and_attach():
    # Tiny valid RGB JPEG created in memory.
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (320, 420), (160, 170, 180)).save(buf, format="JPEG")
    buf.seek(0)
    uploaded = client.post(
        "/v1/assets/photo", headers=AUTH,
        files={"file": ("portrait.jpg", buf.getvalue(), "image/jpeg")}
    )
    assert uploaded.status_code == 200
    args = {"placement": "top_right", "shape": "rounded"}
    assert confirm("attach_latest_profile_photo", args).status_code == 200
    attached = execute("attach_latest_profile_photo", args)
    assert attached.status_code == 200
    assert attached.json()["result"]["attached"] is True

def test_preview_export_requires_latest_version_and_confirmation():
    preview_args = {
        "template_id": "classique",
        "preview_device": "print",
        "include_photo": False
    }
    preview_response = execute("preview_cv", preview_args)
    assert preview_response.status_code == 200
    preview_ref = preview_response.json()["result"]["preview_ref"]

    approve = client.post(
        f"/v1/previews/{preview_ref}/approve-export", headers=AUTH
    )
    assert approve.status_code == 200

    export_args = {
        "template_id": "classique",
        "preview_ref": preview_ref,
        "confirmed_by_user": True
    }
    exported = execute("export_cv_pdf", export_args)
    assert exported.status_code == 200
    export_id = exported.json()["result"]["export_id"]
    pdf = client.get(f"/v1/exports/{export_id}", headers=AUTH)
    assert pdf.status_code == 200
    assert pdf.content[:4] == b"%PDF"

def test_job_offer_analysis_and_proposal():
    analysis = execute("analyze_job_offer", {
        "offer_text": "Nous recherchons un développeur React avec JavaScript, PostgreSQL et communication.",
        "target_language": "fr",
        "target_role": "Développeur web"
    })
    assert analysis.status_code == 200
    ref = analysis.json()["result"]["job_analysis_ref"]

    proposal_args = {
        "job_analysis_ref": ref,
        "changes_proposed": ["Mettre en avant React si cette compétence est confirmée."],
        "facts_to_confirm": ["Confirmer le niveau réel en React."],
        "status": "pending_candidate_approval"
    }
    proposal = execute("propose_cv_tailoring", proposal_args)
    assert proposal.status_code == 200
    proposal_ref = proposal.json()["result"]["tailoring_proposal_ref"]

    apply_args = {
        "tailoring_proposal_ref": proposal_ref,
        "approved_changes": proposal_args["changes_proposed"],
        "approved_by_user": True
    }
    assert execute("apply_cv_tailoring", apply_args).status_code == 409
    assert confirm("apply_cv_tailoring", apply_args).status_code == 200
    applied = execute("apply_cv_tailoring", apply_args)
    assert applied.status_code == 200

def test_all_remaining_tool_handlers_are_executable():
    # Read profile
    assert execute("get_candidate_profile", {}).status_code == 200

    # Facts: approval ticket must correspond to the exact arguments.
    fact = {
        "field": "skill", "value": "FastAPI", "candidate_confirmed": True,
        "evidence_context": "Le candidat a confirmé avoir utilisé FastAPI."
    }
    assert confirm("save_candidate_fact", fact).status_code == 200
    assert execute("save_candidate_fact", fact).status_code == 200

    discovery = execute("ask_experience_discovery_question", {
        "experience_category": "academic_project",
        "target_role": "Développeur web",
        "known_context": "Étudiant en informatique"
    })
    assert discovery.status_code == 200 and "question" in discovery.json()["result"]

    quality = execute("ask_quality_evidence_question", {
        "quality": "problem_solving", "target_role": "Développeur web"
    })
    assert quality.status_code == 200 and "question" in quality.json()["result"]

    bullet = execute("propose_cv_bullet", {
        "source_fact": "A créé une application de suivi de dépenses.",
        "target_role": "Développeur web",
        "proposed_bullet": "Conception d'une application de suivi de dépenses.",
        "verification_questions": ["Quelle technologie avez-vous utilisée ?"],
        "status": "suggestion_pending_confirmation"
    })
    assert bullet.status_code == 200

    experience_args = {
        "type": "personal_project",
        "title": "Portfolio personnel",
        "context": "Création d'un portfolio de développeur",
        "period": "2024-2025",
        "personal_contribution": ["Conception et réalisation de pages web"],
        "tools_confirmed": ["HTML", "CSS"],
        "outcomes_confirmed": ["Portfolio publié"],
        "candidate_confirmed": True
    }
    assert confirm("add_cv_experience", experience_args).status_code == 200
    added = execute("add_cv_experience", experience_args)
    assert added.status_code == 200
    exp_ref = added.json()["result"]["experience_ref"]

    update_args = {
        "experience_ref": exp_ref,
        "fields_to_update": {"title": "Portfolio développeur personnel"},
        "candidate_confirmed": True
    }
    assert confirm("update_cv_experience", update_args).status_code == 200
    assert execute("update_cv_experience", update_args).status_code == 200

    project_args = {
        "title": "Application de budget",
        "project_status": "in_progress",
        "context": "Projet personnel de suivi budgétaire",
        "personal_contribution": ["Définition des fonctionnalités"],
        "tools_confirmed": ["Python"],
        "deliverables_confirmed": ["Prototype"],
        "candidate_confirmed": True
    }
    assert confirm("add_cv_project", project_args).status_code == 200
    assert execute("add_cv_project", project_args).status_code == 200

    plan = execute("create_portfolio_action_plan", {
        "target_role": "Développeur backend",
        "project_idea": "API de gestion de tâches",
        "deliverables": ["API REST", "Documentation"],
        "steps": ["Concevoir le schéma", "Développer les routes", "Tester"]
    })
    assert plan.status_code == 200
    assert plan.json()["result"]["cv_modified"] is False

    section_args = {
        "section": "professional_summary",
        "content": "Développeur junior orienté backend.",
        "candidate_approved": True
    }
    assert confirm("update_cv_section", section_args).status_code == 200
    assert execute("update_cv_section", section_args).status_code == 200

    remove_section_args = {"section": "interests", "confirmed_by_user": True}
    assert confirm("remove_cv_section", remove_section_args).status_code == 200
    assert execute("remove_cv_section", remove_section_args).status_code == 200

    assert execute("set_cv_template", {"template_id": "barre_gauche"}).status_code == 200
    assert execute("reorder_cv_sections", {
        "section_order": ["professional_summary", "skills", "experience", "education"]
    }).status_code == 200

    request_photo = execute("request_profile_photo_upload", {
        "source": "gallery", "purpose": "cv_profile_photo"
    })
    assert request_photo.status_code == 200
    assert request_photo.json()["result"]["client_action"]["type"] == "open_media_picker"

    # Upload a new photo, attach it, crop it, then remove it from the CV.
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (500, 700), (180, 120, 100)).save(buf, format="JPEG")
    buf.seek(0)
    upload = client.post(
        "/v1/assets/photo", headers=AUTH,
        files={"file": ("portrait2.jpg", buf.getvalue(), "image/jpeg")}
    )
    assert upload.status_code == 200

    attach_args = {"placement": "top_left", "shape": "circle"}
    assert confirm("attach_latest_profile_photo", attach_args).status_code == 200
    assert execute("attach_latest_profile_photo", attach_args).status_code == 200

    crop_args = {"crop_preset": "circle", "focal_point": "face_center", "user_approved": True}
    assert confirm("crop_profile_photo", crop_args).status_code == 200
    cropped = execute("crop_profile_photo", crop_args)
    assert cropped.status_code == 200
    photo_asset_id = cropped.json()["result"]["photo_asset_id"]
    file_response = client.get(f"/v1/assets/{photo_asset_id}", headers=AUTH)
    assert file_response.status_code == 200

    remove_photo_args = {"confirmed_by_user": True}
    assert confirm("remove_profile_photo", remove_photo_args).status_code == 200
    assert execute("remove_profile_photo", remove_photo_args).status_code == 200

    # Remove the portfolio experience created above.
    remove_exp_args = {"experience_ref": exp_ref, "confirmed_by_user": True}
    assert confirm("remove_cv_experience", remove_exp_args).status_code == 200
    assert execute("remove_cv_experience", remove_exp_args).status_code == 200


def test_invalid_arguments_are_rejected_by_json_schema():
    response = execute("set_cv_template", {"template_id": "template-inexistant"})
    assert response.status_code == 422

def test_export_rejects_preview_when_draft_changed():
    preview_response = execute("preview_cv", {
        "template_id": "classique", "preview_device": "print", "include_photo": False
    })
    assert preview_response.status_code == 200
    preview_ref = preview_response.json()["result"]["preview_ref"]

    # Mutate the draft after preview creation.
    change = execute("set_cv_template", {"template_id": "encadre"})
    assert change.status_code == 200

    approval = client.post(
        f"/v1/previews/{preview_ref}/approve-export", headers=AUTH
    )
    assert approval.status_code == 409
