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


def test_patch_draft_rejects_invalid_types_instead_of_corrupting_draft():
    before = client.get("/v1/cv/draft", headers=AUTH).json()["cv"]
    response = client.patch(
        "/v1/cv/draft",
        headers=AUTH,
        json={"patch": {"candidate_facts": "pas un objet", "experiences": "abc"}},
    )
    assert response.status_code == 422
    after = client.get("/v1/cv/draft", headers=AUTH).json()["cv"]
    assert after["candidate_facts"] == before["candidate_facts"]
    assert after["experiences"] == before["experiences"]
    assert execute("preview_cv", {
        "template_id": "classique", "preview_device": "print", "include_photo": False
    }).status_code == 200


def test_production_config_rejects_demo_auth():
    import os
    import subprocess
    import sys
    from pathlib import Path

    backend_root = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env.update({"APP_ENV": "production", "AUTH_MODE": "demo"})
    result = subprocess.run(
        [sys.executable, "-c", "import app.config"],
        cwd=backend_root,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode != 0
    assert "production" in result.stderr.lower()


def test_rag_search_returns_reference_chunks():
    response = client.get(
        "/v1/rag/search",
        headers=AUTH,
        params={
            "q": "développeur web React PostgreSQL",
            "profession": "Jeune diplômé en développement web",
            "section": "skills",
            "limit": 3,
        },
    )
    assert response.status_code == 200
    results = response.json()["results"]
    assert results
    assert all(item["section"] == "skills" for item in results)


def _upload_photo(rgb):
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (320, 420), rgb).save(buf, format="JPEG")
    uploaded = client.post(
        "/v1/assets/photo",
        headers=AUTH,
        files={"file": ("portrait-test.jpg", buf.getvalue(), "image/jpeg")},
    )
    assert uploaded.status_code == 200
    return uploaded.json()["asset_id"]


def _attach_photo():
    args = {"placement": "top_right", "shape": "square"}
    assert confirm("attach_latest_profile_photo", args).status_code == 200
    attached = execute("attach_latest_profile_photo", args)
    assert attached.status_code == 200
    return attached.json()["result"]["photo_asset_id"]


def test_attach_confirmation_is_bound_to_asset_seen_at_confirmation():
    _upload_photo((120, 80, 60))
    first_asset = _attach_photo()

    _upload_photo((40, 100, 160))
    args = {"placement": "top_left", "shape": "rounded"}
    assert confirm("attach_latest_profile_photo", args).status_code == 200

    # A newer photo arrives after confirmation: the old confirmation must not silently target it.
    third_asset = _upload_photo((90, 30, 30))
    stale = execute("attach_latest_profile_photo", args)
    assert stale.status_code == 409
    draft = client.get("/v1/cv/draft", headers=AUTH).json()["cv"]
    assert draft["photo_asset_id"] == first_asset
    assert draft["photo_asset_id"] != third_asset


def test_crop_confirmation_is_bound_to_attached_asset():
    _upload_photo((120, 80, 60))
    first_asset = _attach_photo()

    crop_args = {"crop_preset": "square", "focal_point": "center", "user_approved": True}
    assert confirm("crop_profile_photo", crop_args).status_code == 200

    _upload_photo((40, 100, 160))
    second_asset = _attach_photo()
    assert second_asset != first_asset

    stale = execute("crop_profile_photo", crop_args)
    assert stale.status_code == 409
    draft = client.get("/v1/cv/draft", headers=AUTH).json()["cv"]
    assert draft["photo_asset_id"] == second_asset


def _rich_cv_for_layout():
    from app.cv_schema import new_cv

    cv = new_cv("cv-layout-test")
    cv["candidate_facts"] = {
        "full_name": "Testeur Exemple",
        "headline": "Développeur web",
        "location": "Dakar",
        "contact": {"email": "test@example.com", "phone": "+221 770000000"},
    }
    cv["target_role"] = "Développeur web"
    cv["professional_summary"] = "Profil de test pour vérifier la mise en page des modèles Uptone."
    cv["skills"] = [{"name": "PythonTestSkill", "evidence_status": "self_reported"}]
    cv["experiences"] = [{
        "title": "Développeur test", "context": "UPTONEXP", "period": "2025",
        "personal_contribution": ["Réalisé une mission de test"],
        "tools_confirmed": [], "outcomes_confirmed": [],
        "candidate_confirmed": True, "status": "completed", "type": "employment",
    }]
    cv["education"] = [{"qualification": "Licence test", "institution": "Université test", "period": "2024"}]
    cv["languages"] = [{"name": "Français", "level": "courant"}]
    cv["certifications"] = [{"name": "CertificationTest"}]
    return cv


def _pdf_fragments(path):
    pytest = __import__("pytest")
    pypdf = pytest.importorskip("pypdf")
    fragments = []

    def visitor(text, cm, tm, font, size):
        if text.strip():
            x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
            y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
            fragments.append((text, x, y))

    for page in pypdf.PdfReader(str(path)).pages:
        page.extract_text(visitor_text=visitor)
    return fragments


def _fragment_x(fragments, term):
    matches = [x for text, x, _y in fragments if term.lower() in text.lower()]
    assert matches, f"Fragment introuvable : {term}"
    return matches[0]


def test_all_layout_templates_render_a_pdf(tmp_path):
    from app.pdf_renderer import render_cv_pdf

    for template in ("classique", "colonne_titres", "barre_gauche", "barre_droite", "bandeau", "chronologie", "encadre", "lisere"):
        path = tmp_path / f"{template}.pdf"
        render_cv_pdf(_rich_cv_for_layout(), path, template_id=template)
        assert path.read_bytes()[:4] == b"%PDF"


def test_right_sidebar_template_places_contact_in_sidebar(tmp_path):
    from app.pdf_renderer import render_cv_pdf

    path = tmp_path / "barre_droite.pdf"
    render_cv_pdf(_rich_cv_for_layout(), path, template_id="barre_droite")
    fragments = _pdf_fragments(path)
    assert _fragment_x(fragments, "test@example.com") > 420


def test_column_titles_template_places_content_in_right_column(tmp_path):
    from app.pdf_renderer import render_cv_pdf

    path = tmp_path / "colonne_titres.pdf"
    render_cv_pdf(_rich_cv_for_layout(), path, template_id="colonne_titres")
    fragments = _pdf_fragments(path)
    assert _fragment_x(fragments, "Compétences") < 176
    assert _fragment_x(fragments, "PythonTestSkill") >= 165


def test_confirmation_cannot_be_consumed_twice_concurrently(monkeypatch):
    import threading
    from uuid import uuid4

    from fastapi import HTTPException
    from sqlalchemy.orm import Session

    from app.database import SessionLocal
    from app.tool_service import _consume_confirmation, create_confirmation

    args = {
        "type": "academic_project",
        "title": f"Confirmation atomique {uuid4().hex}",
        "context": "Test de concurrence",
        "period": "2025",
        "personal_contribution": ["Vérification atomique"],
        "candidate_confirmed": True,
    }
    db = SessionLocal()
    try:
        create_confirmation(db, "local-demo-user", "add_cv_experience", args)
    finally:
        db.close()

    barrier = threading.Barrier(2)
    original_scalar = Session.scalar

    def patched_scalar(self, *a, **kw):
        result = original_scalar(self, *a, **kw)
        if result is not None and result.__class__.__name__ == "Confirmation":
            try:
                barrier.wait(timeout=3)
            except threading.BrokenBarrierError:
                pass
        return result

    monkeypatch.setattr(Session, "scalar", patched_scalar)
    results = []

    def worker():
        session = SessionLocal()
        try:
            _consume_confirmation(session, "local-demo-user", "add_cv_experience", args)
            results.append("ok")
        except HTTPException as exc:
            results.append(str(exc.status_code))
        finally:
            session.close()

    threads = [threading.Thread(target=worker), threading.Thread(target=worker)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=15)

    assert sorted(results) == ["409", "ok"]
