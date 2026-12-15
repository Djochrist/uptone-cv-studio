import copy
import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException
from jsonschema import Draft202012Validator
from PIL import Image, ImageOps
from sqlalchemy import select, desc, update
from sqlalchemy.orm import Session

from app.config import (
    ASSET_DIR, PREVIEW_DIR, EXPORT_DIR, MAX_OFFER_CHARS, PREVIEW_TTL_HOURS
)
from app.cv_schema import (
    new_cv, touch, ALLOWED_TEMPLATES, REMOVABLE_SECTIONS, DEFAULT_SECTION_ORDER
)
from app.models import (
    CvDraft, Asset, Preview, ExportedFile, Suggestion, JobAnalysis,
    TailoringProposal, Confirmation, AuditEvent, utcnow
)
from app.pdf_renderer import render_cv_pdf

DATA_DIR = Path(__file__).parent / "data"
TOOLS_FILE = DATA_DIR / "tool_definitions_v3.json"
OPENAI_TOOLS_FILE = DATA_DIR / "openai_tools_v3.json"
POLICY_FILE = DATA_DIR / "tool_registry_policy.json"
TOOL_DEFS = json.loads(TOOLS_FILE.read_text(encoding="utf-8"))
OPENAI_TOOLS = json.loads(OPENAI_TOOLS_FILE.read_text(encoding="utf-8"))
POLICY = {x["name"]: x for x in json.loads(POLICY_FILE.read_text(encoding="utf-8"))}
TOOL_BY_NAME = {x["name"]: x for x in TOOL_DEFS}
VALIDATORS = {
    name: Draft202012Validator(tool["parameters"])
    for name, tool in TOOL_BY_NAME.items()
}

EXPERIENCE_TYPES = {
    "employment", "internship", "academic_project", "practical_lab",
    "thesis_research", "personal_project", "volunteering", "student_leadership",
    "peer_tutoring", "informal_family_activity", "independent_mission",
    "competition", "open_source", "informal_service", "content_creation",
    "extracurricular_activity"
}

DISCOVERY_QUESTIONS = {
    "academic_project": "Avez-vous réalisé un travail de fin de cours, un projet de groupe, une étude ou une recherche pendant votre formation ? Quel était le sujet et quelle partie avez-vous personnellement réalisée ?",
    "practical_lab": "Avez-vous effectué des travaux pratiques ou des exercices techniques ? Décrivez un exercice concret, les outils utilisés et le résultat obtenu.",
    "thesis_research": "Avez-vous réalisé un mémoire, une recherche ou une étude ? Quelle problématique avez-vous traitée, quelle méthode avez-vous utilisée et quel livrable avez-vous produit ?",
    "personal_project": "Avez-vous créé quelque chose de votre propre initiative : application, site, activité, contenu, prototype ou projet ? Que fonctionne-t-il aujourd'hui et quelle a été votre contribution ?",
    "volunteering": "Avez-vous aidé une association, une communauté, une école, une église ou un événement sans rémunération ? Qu'avez-vous organisé ou réalisé ?",
    "student_leadership": "Avez-vous représenté une classe, coordonné un groupe, organisé une activité ou assumé une responsabilité au sein d'un établissement ?",
    "peer_tutoring": "Avez-vous déjà aidé d'autres étudiants ou personnes à comprendre une matière, utiliser un outil ou apprendre une compétence ? Donnez un exemple.",
    "informal_family_activity": "Avez-vous contribué à une activité familiale ou à un petit commerce : ventes, stocks, caisse, commandes, livraison ou organisation ? Quelles tâches faisiez-vous réellement ?",
    "independent_mission": "Avez-vous réalisé une mission pour un particulier ou une organisation, même ponctuelle et non déclarée ? Quel était le besoin et quel résultat avez-vous livré ?",
    "competition": "Avez-vous participé à un concours, hackathon, compétition, olympiade ou challenge ? Quel rôle avez-vous joué et jusqu'où êtes-vous arrivé ?",
    "open_source": "Avez-vous contribué à un projet open source, corrigé un bug, documenté un logiciel ou publié du code ? Où peut-on voir votre contribution ?",
    "informal_service": "Avez-vous rendu régulièrement un service à des clients, voisins ou membres de votre communauté ? Que faisiez-vous et comment vous organisiez-vous ?",
    "content_creation": "Avez-vous créé des vidéos, articles, tutoriels, visuels, podcasts ou publications ? Sur quels sujets et avec quels outils ?",
    "sports_leadership": "Avez-vous encadré une équipe sportive, organisé des entraînements ou assumé une responsabilité pendant une activité sportive ?",
    "self_learning": "Avez-vous appris une compétence par vous-même et réalisé un exercice ou un projet pour la démontrer ? Montrez ce que vous avez produit.",
    "internship": "Avez-vous effectué un stage, une immersion ou une période d'observation ? Dans quelle structure, pendant combien de temps et quelles tâches avez-vous réellement effectuées ?"
}
QUALITY_QUESTIONS = {
    "organization": "Racontez une situation où vous avez dû organiser plusieurs tâches ou respecter un planning. Comment vous y êtes-vous pris ?",
    "problem_solving": "Décrivez un problème concret que vous avez rencontré. Comment l'avez-vous analysé et résolu ?",
    "teamwork": "Parlez d'un travail réalisé avec d'autres personnes. Quelle était votre contribution personnelle ?",
    "communication": "Donnez un exemple où vous avez dû expliquer une idée, écouter un besoin ou transmettre une information importante.",
    "adaptability": "Racontez une situation où vous avez dû vous adapter à un changement ou apprendre rapidement quelque chose de nouveau.",
    "attention_to_detail": "Donnez un exemple où la vérification de détails a permis d'éviter une erreur ou d'améliorer un résultat.",
    "autonomy": "Quelle tâche avez-vous menée de manière autonome, du début jusqu'au résultat ?",
    "initiative": "Avez-vous déjà proposé ou lancé une amélioration sans qu'on vous le demande ? Que s'est-il passé ?",
    "reliability": "Décrivez une responsabilité que d'autres personnes vous ont confiée et comment vous l'avez respectée.",
    "time_management": "Comment avez-vous géré une situation avec plusieurs échéances rapprochées ?",
    "customer_orientation": "Avez-vous déjà aidé un client ou un utilisateur à résoudre un besoin ? Comment avez-vous procédé ?",
    "coordination": "Avez-vous coordonné plusieurs personnes ou étapes pour atteindre un objectif ?",
    "perseverance": "Décrivez un objectif difficile que vous avez poursuivi malgré des obstacles.",
    "conflict_resolution": "Avez-vous contribué à résoudre un désaccord ou un malentendu ? Quelle a été votre démarche ?",
    "learning_agility": "Quelle compétence avez-vous apprise rapidement pour accomplir une tâche ou terminer un projet ?"
}

def _uid(prefix):
    return f"{prefix}_{uuid4().hex}"

def canonical_hash(data):
    raw = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()

def validate_tool_args(tool_name, arguments):
    if tool_name not in TOOL_BY_NAME:
        raise HTTPException(status_code=404, detail=f"Outil inconnu : {tool_name}")
    errors = sorted(VALIDATORS[tool_name].iter_errors(arguments), key=lambda e: list(e.path))
    if errors:
        raise HTTPException(status_code=422, detail=[
            {"path": list(err.path), "message": err.message} for err in errors
        ])
    return TOOL_BY_NAME[tool_name]

def _draft(db: Session, user_id: str):
    row = db.get(CvDraft, user_id)
    if row is None:
        data = new_cv()
        row = CvDraft(user_id=user_id, cv_id=data["cv_id"], content=data, version=1)
        db.add(row)
        db.commit()
        db.refresh(row)
    return row

def _audit(db, user_id, action, details):
    db.add(AuditEvent(id=_uid("audit"), user_id=user_id, action=action, details=details))
    db.commit()

def _save_draft(db, row, content, action, details=None):
    row.content = content
    row.version += 1
    row.updated_at = utcnow()
    db.add(row)
    if details is not None:
        db.add(AuditEvent(
            id=_uid("audit"), user_id=row.user_id,
            action=action, details=details
        ))
    db.commit()
    db.refresh(row)
    return row

def _latest_profile_asset(db: Session, user_id: str):
    return db.scalar(
        select(Asset).where(
            Asset.user_id == user_id, Asset.kind == "profile_photo"
        ).order_by(desc(Asset.created_at))
    )


def _confirmation_resource_ref(db: Session, user_id: str, tool_name: str):
    """Fige la ressource photo visée au moment où l'utilisateur confirme."""
    if tool_name == "attach_latest_profile_photo":
        asset = _latest_profile_asset(db, user_id)
        if asset is None:
            raise HTTPException(status_code=409, detail="Aucune photo n'a encore été téléversée.")
        return asset.id
    if tool_name in ("crop_profile_photo", "remove_profile_photo"):
        row = db.get(CvDraft, user_id)
        asset_id = row.content.get("photo_asset_id") if row else None
        if not asset_id:
            raise HTTPException(status_code=409, detail="Aucune photo n'est associée au CV.")
        return asset_id
    return None


def create_confirmation(db: Session, user_id: str, tool_name: str, arguments: dict):
    validate_tool_args(tool_name, arguments)
    policy = POLICY.get(tool_name, {})
    requires = bool(policy.get("requires_candidate_confirmation"))
    if tool_name == "update_cv_experience":
        requires = True
    if not requires:
        raise HTTPException(status_code=400, detail="Cet outil ne nécessite pas de confirmation préalable.")
    record = Confirmation(
        id=_uid("confirm"), user_id=user_id, tool_name=tool_name,
        args_hash=canonical_hash(arguments),
        resource_ref=_confirmation_resource_ref(db, user_id, tool_name),
        expires_at=utcnow() + timedelta(minutes=10)
    )
    db.add(record)
    db.commit()
    return {"confirmation_ref": record.id, "expires_in_seconds": 600}

def _consume_confirmation(db, user_id, tool_name, args):
    policy = POLICY.get(tool_name, {})
    requires = bool(policy.get("requires_candidate_confirmation")) or tool_name == "update_cv_experience"
    if not requires:
        return None
    now = utcnow()
    # Sélectionne seulement le candidat le plus récent, puis consomme par un
    # UPDATE conditionnel atomique : deux requêtes concurrentes ne peuvent
    # pas toutes deux passer le filtre consumed=False.
    row = db.scalar(
        select(Confirmation).where(
            Confirmation.user_id == user_id,
            Confirmation.tool_name == tool_name,
            Confirmation.args_hash == canonical_hash(args),
            Confirmation.consumed.is_(False),
            Confirmation.expires_at > now
        ).order_by(desc(Confirmation.created_at))
    )
    if row is None:
        raise HTTPException(
            status_code=409,
            detail="Confirmation explicite absente ou expirée. Demandez au candidat de confirmer cette action dans l'interface."
        )
    result = db.execute(
        update(Confirmation)
        .where(
            Confirmation.id == row.id,
            Confirmation.user_id == user_id,
            Confirmation.tool_name == tool_name,
            Confirmation.args_hash == canonical_hash(args),
            Confirmation.consumed.is_(False),
            Confirmation.expires_at > now,
        )
        .values(consumed=True)
        # SQLite renvoie expires_at sans tz dans l'identity map ; éviter une
        # réévaluation ORM Python de la condition pendant la synchronisation.
        .execution_options(synchronize_session=False)
    )
    db.commit()
    if result.rowcount != 1:
        raise HTTPException(
            status_code=409,
            detail="Confirmation explicite absente ou expirée. Demandez au candidat de confirmer cette action dans l'interface."
        )
    confirmed = db.get(Confirmation, row.id)
    if confirmed is not None:
        db.refresh(confirmed)
        db.expunge(confirmed)
    return confirmed

def _append_confirmed_fact(cv, field, value, evidence=None):
    cv.setdefault("confirmed_facts", []).append({
        "field": field, "value": value, "evidence_context": evidence,
        "status": "confirmed_fact", "recorded_at": utcnow().isoformat()
    })

def _require_owner_asset(db, user_id, asset_id):
    asset = db.get(Asset, asset_id)
    if not asset or asset.user_id != user_id:
        raise HTTPException(status_code=404, detail="Ressource introuvable.")
    return asset

def _render_path(cv, user_id, template_id, include_photo, kind):
    photo_path = None
    asset_id = cv.get("photo_asset_id") if include_photo else None
    if asset_id:
        # Caller only passes a CV scoped to current owner; ownership checked before render.
        photo_path = asset_id
    path = (PREVIEW_DIR if kind == "preview" else EXPORT_DIR) / f"{_uid(kind)}.pdf"
    render_cv_pdf(cv, path, template_id=template_id, photo_path=photo_path,
                  watermark=(kind == "preview"))
    return str(path)

def execute_tool(db: Session, user_id: str, tool_name: str, arguments: dict):
    validate_tool_args(tool_name, arguments)
    confirmation = _consume_confirmation(db, user_id, tool_name, arguments)
    row = _draft(db, user_id)
    cv = copy.deepcopy(row.content)
    a = arguments
    result = {}

    if tool_name == "get_candidate_profile":
        return {"cv": cv, "draft_version": row.version}

    if tool_name == "save_candidate_fact":
        field, value = a["field"], a["value"].strip()
        if not value:
            raise HTTPException(422, detail="La valeur ne peut pas être vide.")
        if field == "target_role":
            cv["target_role"] = value
        elif field == "education":
            cv.setdefault("education", []).append({
                "qualification": value, "institution": None,
                "period": None, "status": "not_confirmed"
            })
        elif field == "skill":
            if not any((x.get("name","").lower() == value.lower()) for x in cv.setdefault("skills", [])):
                cv["skills"].append({"name": value, "level": None, "evidence_status": "self_reported", "evidence": [a.get("evidence_context","")] if a.get("evidence_context") else []})
        elif field == "language":
            cv.setdefault("languages", []).append({"name": value, "level": None, "level_evidence": a.get("evidence_context")})
        elif field == "certification":
            cv.setdefault("certifications", []).append({"name": value, "issuer": None, "date": None, "credential_confirmed": True})
        elif field == "contact":
            contact = cv["candidate_facts"].setdefault("contact", {})
            email = re.search(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", value)
            phone = re.search(r"\+?[\d][\d\s().-]{6,}\d", value)
            if email: contact["email"] = email.group(0)
            if phone: contact["phone"] = phone.group(0).strip()
            if not email and not phone: contact["other"] = value
        elif field in ("experience_fact", "project_fact"):
            cv.setdefault("confirmed_facts", []).append({
                "field": field, "value": value,
                "status": "confirmed_fact",
                "evidence_context": a.get("evidence_context")
            })
        else:
            _append_confirmed_fact(cv, field, value, a.get("evidence_context"))
        if field not in ("experience_fact", "project_fact"):
            _append_confirmed_fact(cv, field, value, a.get("evidence_context"))
        touch(cv)
        row = _save_draft(db, row, cv, tool_name, {"field": field})
        result = {"saved": True, "field": field, "draft_version": row.version}

    elif tool_name == "ask_experience_discovery_question":
        category = a["experience_category"]
        result = {
            "question": DISCOVERY_QUESTIONS[category],
            "category": category,
            "target_role": a["target_role"],
            "known_context": a.get("known_context"),
            "changes_made": False
        }

    elif tool_name == "ask_quality_evidence_question":
        quality = a["quality"]
        result = {"question": QUALITY_QUESTIONS[quality], "quality": quality, "target_role": a["target_role"], "changes_made": False}

    elif tool_name == "propose_cv_bullet":
        suggestion = Suggestion(
            id=_uid("sugg"), user_id=user_id,
            payload={
                "source_fact": a["source_fact"],
                "target_role": a["target_role"],
                "proposed_bullet": a["proposed_bullet"],
                "verification_questions": a["verification_questions"],
            },
            status="suggestion_pending_confirmation"
        )
        db.add(suggestion)
        db.commit()
        result = {"suggestion_ref": suggestion.id, "status": suggestion.status, **suggestion.payload}

    elif tool_name == "add_cv_experience":
        if a["type"] not in EXPERIENCE_TYPES:
            raise HTTPException(422, detail="Type d'expérience invalide.")
        period = a.get("period")
        period_lower = (period or "").lower()
        current_markers = ("en cours", "à ce jour", "aujourd'hui", "présent", "present", "ongoing", "current")
        experience_status = "in_progress" if any(marker in period_lower for marker in current_markers) else "completed"
        exp = {
            "id": _uid("exp"), "type": a["type"], "title": a["title"].strip(),
            "context": a["context"].strip(), "organization": None,
            "period": period, "personal_contribution": a["personal_contribution"],
            "tools_confirmed": a.get("tools_confirmed", []),
            "outcomes_confirmed": a.get("outcomes_confirmed", []),
            "status": experience_status, "candidate_confirmed": True,
            "evidence_refs": [], "notes": []
        }
        if not exp["title"] or not exp["context"]:
            raise HTTPException(422, detail="Le titre et le contexte sont obligatoires.")
        cv.setdefault("experiences", []).append(exp)
        touch(cv)
        row = _save_draft(db, row, cv, tool_name, {"experience_ref": exp["id"], "type": exp["type"]})
        result = {"experience_ref": exp["id"], "experience": exp, "draft_version": row.version}

    elif tool_name == "update_cv_experience":
        exp = next((x for x in cv.get("experiences", []) if x.get("id") == a["experience_ref"]), None)
        if not exp:
            raise HTTPException(404, detail="Expérience introuvable dans ce CV.")
        allowed = {"title","context","period","personal_contribution","tools_confirmed","outcomes_confirmed"}
        for key, value in a["fields_to_update"].items():
            if key not in allowed:
                raise HTTPException(422, detail=f"Champ non modifiable : {key}")
            exp[key] = value
        touch(cv)
        row = _save_draft(db, row, cv, tool_name, {"experience_ref": exp["id"], "fields": list(a["fields_to_update"])})
        result = {"updated": True, "experience": exp, "draft_version": row.version}

    elif tool_name == "remove_cv_experience":
        before = len(cv.get("experiences", []))
        cv["experiences"] = [x for x in cv.get("experiences", []) if x.get("id") != a["experience_ref"]]
        if len(cv["experiences"]) == before:
            raise HTTPException(404, detail="Expérience introuvable dans ce CV.")
        touch(cv)
        row = _save_draft(db, row, cv, tool_name, {"experience_ref": a["experience_ref"]})
        result = {"removed": True, "draft_version": row.version}

    elif tool_name == "add_cv_project":
        project = {
            "id": _uid("proj"), "type": "personal_project",
            "title": a["title"].strip(), "context": a["context"].strip(),
            "organization": None, "period": None,
            "personal_contribution": a["personal_contribution"],
            "tools_confirmed": a.get("tools_confirmed", []),
            "outcomes_confirmed": a.get("deliverables_confirmed", []),
            "status": a["project_status"], "candidate_confirmed": True,
            "evidence_refs": [], "notes": []
        }
        if not project["title"] or not project["context"]:
            raise HTTPException(422, detail="Le titre et le contexte du projet sont obligatoires.")
        cv.setdefault("projects", []).append(project)
        touch(cv)
        row = _save_draft(db, row, cv, tool_name, {"project_ref": project["id"], "status": project["status"]})
        result = {"project_ref": project["id"], "project": project, "draft_version": row.version}

    elif tool_name == "create_portfolio_action_plan":
        result = {
            "plan_ref": _uid("plan"),
            "target_role": a["target_role"],
            "project_idea": a["project_idea"],
            "deliverables": a["deliverables"],
            "steps": a["steps"],
            "status": "proposed_future",
            "cv_modified": False,
            "message": "Ce projet est une proposition future et ne doit pas être présenté comme une expérience déjà réalisée."
        }

    elif tool_name == "update_cv_section":
        section = a["section"]
        cv.setdefault("section_overrides", {})[section] = a["content"]
        if section == "professional_summary":
            cv["professional_summary"] = a["content"]
        touch(cv)
        row = _save_draft(db, row, cv, tool_name, {"section": section})
        result = {"updated": True, "section": section, "draft_version": row.version}

    elif tool_name == "remove_cv_section":
        section = a["section"]
        if section not in REMOVABLE_SECTIONS:
            raise HTTPException(422, detail="Cette section ne peut pas être supprimée.")
        cv["hidden_sections"] = list(set(cv.get("hidden_sections", [])) | {section})
        touch(cv)
        row = _save_draft(db, row, cv, tool_name, {"section": section})
        result = {"removed_from_display": True, "section": section, "draft_version": row.version}

    elif tool_name == "set_cv_template":
        cv["template_id"] = a["template_id"]
        row = _save_draft(db, row, cv, tool_name, {"template_id": a["template_id"]})
        result = {"template_id": a["template_id"], "draft_version": row.version}

    elif tool_name == "reorder_cv_sections":
        order = a["section_order"]
        if len(order) != len(set(order)):
            raise HTTPException(422, detail="Les sections ne peuvent pas être répétées.")
        # Preserve the three core sections even if the model omits them from its requested order.
        required_sections = ["skills", "experience", "education"]
        cv["section_order"] = order + [x for x in required_sections if x not in order]
        row = _save_draft(db, row, cv, tool_name, {"section_order": order})
        result = {"section_order": order, "draft_version": row.version}

    elif tool_name == "request_profile_photo_upload":
        result = {
            "client_action": {
                "type": "open_media_picker",
                "source": a["source"],
                "purpose": a["purpose"]
            },
            "message": "Ouvrez le sélecteur de média. Une photo n'est pas encore téléversée."
        }

    elif tool_name == "attach_latest_profile_photo":
        confirmed_asset_id = confirmation.resource_ref if confirmation else None
        if not confirmed_asset_id:
            raise HTTPException(
                status_code=409,
                detail="Confirmation photo sans asset associé. Importez puis confirmez à nouveau la photo."
            )
        latest_asset = _latest_profile_asset(db, user_id)
        if latest_asset is None or latest_asset.id != confirmed_asset_id:
            raise HTTPException(
                status_code=409,
                detail="La photo a changé après la confirmation. Vérifiez la dernière photo importée puis confirmez à nouveau."
            )
        asset = _require_owner_asset(db, user_id, confirmed_asset_id)
        attached_asset = asset
        if a["shape"] in ("circle", "rounded"):
            with Image.open(asset.path) as source_image:
                image = ImageOps.exif_transpose(source_image).convert("RGBA")
                from PIL import ImageDraw
                mask = Image.new("L", image.size, 0)
                draw = ImageDraw.Draw(mask)
                if a["shape"] == "circle":
                    draw.ellipse((0, 0, image.width - 1, image.height - 1), fill=255)
                else:
                    radius = max(12, min(image.size) // 10)
                    draw.rounded_rectangle(
                        (0, 0, image.width - 1, image.height - 1),
                        radius=radius, fill=255
                    )
                image.putalpha(mask)
                shaped_id = _uid("asset")
                shaped_path = ASSET_DIR / f"{shaped_id}.png"
                image.save(shaped_path, format="PNG", optimize=True)
            attached_asset = Asset(
                id=shaped_id, user_id=user_id, path=str(shaped_path),
                mime_type="image/png", kind="profile_photo", is_attached=True
            )
            db.add(attached_asset)
        else:
            asset.is_attached = True
        cv["photo_asset_id"] = attached_asset.id
        cv["photo_placement"] = a["placement"]
        cv["photo_shape"] = a["shape"]
        row = _save_draft(
            db, row, cv, tool_name,
            {"asset_id": attached_asset.id, "placement": a["placement"], "shape": a["shape"]}
        )
        result = {
            "attached": True, "photo_asset_id": attached_asset.id,
            "placement": a["placement"], "shape": a["shape"],
            "draft_version": row.version
        }

    elif tool_name == "crop_profile_photo":
        if not cv.get("photo_asset_id"):
            raise HTTPException(409, detail="Aucune photo n'est associée au CV.")
        if not confirmation or confirmation.resource_ref != cv.get("photo_asset_id"):
            raise HTTPException(
                status_code=409,
                detail="La photo confirmée a changé. Vérifiez l'aperçu puis confirmez à nouveau le recadrage."
            )
        asset = _require_owner_asset(db, user_id, cv["photo_asset_id"])
        source = Path(asset.path)
        with Image.open(source) as img:
            img = ImageOps.exif_transpose(img).convert("RGB")
            w, h = img.size
            ratio = {
                "square": 1.0, "portrait_4_5": 4 / 5,
                "circle": 1.0, "original": w / h
            }[a["crop_preset"]]
            if a["crop_preset"] == "original":
                cropped = img.copy()
            else:
                target_w, target_h = (
                    (w, int(w / ratio)) if w / h > ratio else (int(h * ratio), h)
                )
                if a["focal_point"] == "top":
                    top = 0
                elif a["focal_point"] == "face_center":
                    top = max(0, int((h - target_h) * 0.30))
                else:
                    top = max(0, (h - target_h) // 2)
                left = max(0, (w - target_w) // 2)
                cropped = img.crop((
                    left, top, min(w, left + target_w), min(h, top + target_h)
                ))
                cropped = ImageOps.fit(
                    cropped, (900, int(900 / ratio)),
                    method=Image.Resampling.LANCZOS
                )
            new_asset_id = _uid("asset")
            output_shape = cv.get("photo_shape", "square")
            if a["crop_preset"] == "circle" or output_shape == "circle":
                from PIL import ImageDraw
                alpha_mask = Image.new("L", cropped.size, 0)
                ImageDraw.Draw(alpha_mask).ellipse(
                    (0, 0, cropped.width - 1, cropped.height - 1), fill=255
                )
                cropped.putalpha(alpha_mask)
                new_path = ASSET_DIR / f"{new_asset_id}.png"
                cropped.save(new_path, format="PNG", optimize=True)
                new_mime = "image/png"
            elif output_shape == "rounded":
                from PIL import ImageDraw
                alpha_mask = Image.new("L", cropped.size, 0)
                radius = max(12, min(cropped.size) // 10)
                ImageDraw.Draw(alpha_mask).rounded_rectangle(
                    (0, 0, cropped.width - 1, cropped.height - 1),
                    radius=radius, fill=255
                )
                cropped.putalpha(alpha_mask)
                new_path = ASSET_DIR / f"{new_asset_id}.png"
                cropped.save(new_path, format="PNG", optimize=True)
                new_mime = "image/png"
            else:
                new_path = ASSET_DIR / f"{new_asset_id}.jpg"
                cropped.convert("RGB").save(
                    new_path, format="JPEG", quality=90, optimize=True
                )
                new_mime = "image/jpeg"

        new_asset = Asset(
            id=new_asset_id, user_id=user_id, path=str(new_path),
            mime_type=new_mime, kind="profile_photo", is_attached=True
        )
        db.add(new_asset)
        cv["photo_asset_id"] = new_asset_id
        row = _save_draft(
            db, row, cv, tool_name,
            {"asset_id": new_asset_id, "crop_preset": a["crop_preset"],
             "focal_point": a["focal_point"]}
        )
        result = {
            "cropped": True, "photo_asset_id": new_asset_id,
            "draft_version": row.version
        }

    elif tool_name == "remove_profile_photo":
        if not confirmation or confirmation.resource_ref != cv.get("photo_asset_id"):
            raise HTTPException(
                status_code=409,
                detail="La photo confirmée a changé. Confirmez à nouveau le retrait de la photo actuelle."
            )
        old = cv.get("photo_asset_id")
        cv["photo_asset_id"] = None
        row = _save_draft(db, row, cv, tool_name, {"detached_asset_id": old})
        result = {"removed_from_cv": True, "source_file_preserved": True, "draft_version": row.version}

    elif tool_name == "preview_cv":
        template = a["template_id"]
        photo_path = None
        if a["include_photo"] and cv.get("photo_asset_id"):
            asset = _require_owner_asset(db, user_id, cv["photo_asset_id"])
            photo_path = asset.path
        preview_ref = _uid("preview")
        path = PREVIEW_DIR / f"{preview_ref}.pdf"
        render_cv_pdf(
            cv, path, template_id=template, photo_path=photo_path,
            photo_shape=cv.get("photo_shape", "square"),
            photo_placement=cv.get("photo_placement", "top_right"),
            watermark=True
        )
        preview = Preview(
            id=preview_ref, user_id=user_id, draft_version=row.version,
            template_id=template, path=str(path)
        )
        db.add(preview)
        db.commit()
        result = {
            "preview_ref": preview_ref,
            "preview_url": f"/v1/previews/{preview_ref}",
            "draft_version": row.version,
            "template_id": template,
            "preview_device": a["preview_device"],
            "expires_in_hours": PREVIEW_TTL_HOURS
        }

    elif tool_name == "export_cv_pdf":
        preview = db.get(Preview, a["preview_ref"])
        if not preview or preview.user_id != user_id:
            raise HTTPException(404, detail="Aperçu introuvable.")
        created_at = preview.created_at
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        if created_at < utcnow() - timedelta(hours=PREVIEW_TTL_HOURS):
            raise HTTPException(410, detail="Aperçu expiré; générez un nouvel aperçu.")
        if preview.draft_version != row.version:
            raise HTTPException(409, detail="Le CV a changé depuis l'aperçu. Prévisualisez à nouveau.")
        if preview.template_id != a["template_id"]:
            raise HTTPException(409, detail="Le modèle ne correspond pas à l'aperçu validé.")
        path = EXPORT_DIR / f"{_uid('export')}.pdf"
        photo_path = None
        if cv.get("photo_asset_id"):
            asset = _require_owner_asset(db, user_id, cv["photo_asset_id"])
            photo_path = asset.path
        render_cv_pdf(
            cv, path, template_id=a["template_id"], photo_path=photo_path,
            photo_shape=cv.get("photo_shape", "square"),
            photo_placement=cv.get("photo_placement", "top_right"),
            watermark=False
        )
        export_id = _uid("export")
        # Rename to stable opaque export identifier.
        final_path = EXPORT_DIR / f"{export_id}.pdf"
        Path(path).replace(final_path)
        exported = ExportedFile(
            id=export_id, user_id=user_id, draft_version=row.version, path=str(final_path)
        )
        db.add(exported)
        cv["review_status"] = "exported"
        row.content = cv
        row.version += 1
        row.updated_at = utcnow()
        db.add(row)
        db.add(AuditEvent(id=_uid("audit"), user_id=user_id, action=tool_name, details={"export_id": export_id, "preview_ref": preview.id}))
        db.commit()
        result = {"export_id": export_id, "download_url": f"/v1/exports/{export_id}", "draft_version": row.version}

    elif tool_name == "analyze_job_offer":
        text = a["offer_text"].strip()
        if not text:
            raise HTTPException(422, detail="Le texte de l'offre est vide.")
        if len(text) > MAX_OFFER_CHARS:
            raise HTTPException(413, detail=f"L'offre dépasse {MAX_OFFER_CHARS} caractères.")
        sentences = [x.strip() for x in re.split(r"(?<=[.!?])\s+|\n+", text) if len(x.strip()) > 20]
        keywords = []
        terms = [
            "python","javascript","typescript","react","java","sql","postgresql","excel",
            "communication","gestion de projet","anglais","français","analyse","leadership",
            "vente","marketing","comptabilité","cybersécurité","cloud","docker","git",
            "machine learning","data analysis","customer service","problem solving"
        ]
        lower = text.lower()
        keywords = [term for term in terms if term in lower]
        payload = {
            "target_role": a.get("target_role"),
            "target_language": a["target_language"],
            "responsibilities_and_requirements": sentences[:30],
            "matched_known_keywords": keywords,
            "source_text_length": len(text),
            "analysis_method": "extraction heuristique backend; le modèle peut compléter l'analyse en restant fidèle au texte fourni"
        }
        record = JobAnalysis(id=_uid("job"), user_id=user_id, payload=payload)
        db.add(record)
        db.commit()
        result = {"job_analysis_ref": record.id, **payload}

    elif tool_name == "propose_cv_tailoring":
        analysis = db.get(JobAnalysis, a["job_analysis_ref"])
        if not analysis or analysis.user_id != user_id:
            raise HTTPException(404, detail="Analyse d'offre introuvable.")
        proposal = TailoringProposal(
            id=_uid("tailor"), user_id=user_id, analysis_id=analysis.id,
            payload={
                "changes_proposed": a["changes_proposed"],
                "facts_to_confirm": a["facts_to_confirm"],
                "status": "pending_candidate_approval"
            }
        )
        db.add(proposal)
        db.commit()
        result = {"tailoring_proposal_ref": proposal.id, **proposal.payload}

    elif tool_name == "apply_cv_tailoring":
        proposal = db.get(TailoringProposal, a["tailoring_proposal_ref"])
        if not proposal or proposal.user_id != user_id:
            raise HTTPException(404, detail="Proposition introuvable.")
        if proposal.status != "pending_candidate_approval":
            raise HTTPException(409, detail="Cette proposition a déjà été traitée.")
        offered = set(proposal.payload["changes_proposed"])
        approved = set(a["approved_changes"])
        if not approved.issubset(offered):
            raise HTTPException(422, detail="Un changement approuvé ne figure pas dans la proposition.")
        proposal.status = "approved"
        proposal.payload = {**proposal.payload, "approved_changes": list(approved), "approved_at": utcnow().isoformat()}
        cv.setdefault("tailoring_applied", []).append({
            "proposal_ref": proposal.id,
            "approved_changes": list(approved),
            "status": "approved_instructions_pending_cv_text_update"
        })
        touch(cv)
        row = _save_draft(db, row, cv, tool_name, {"proposal_ref": proposal.id, "approved_count": len(approved)})
        db.add(proposal)
        db.commit()
        result = {
            "approved": True,
            "approved_changes": list(approved),
            "draft_version": row.version,
            "next_step": "Actualiser le texte des sections avec update_cv_section après rédaction et vérification des faits."
        }

    else:
        raise HTTPException(501, detail=f"Outil non implémenté : {tool_name}")

    return result
