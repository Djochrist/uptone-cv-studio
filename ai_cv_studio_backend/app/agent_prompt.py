"""Prompt, parsing et formatage du modèle agent Uptone.

Le modèle Qwen3-4B a été entraîné avec un format texte précis :
- message système fixe (aucun schéma d'outil injecté) ;
- appel d'outil = message assistant contenant
  ``<tool_call>{"name": "...", "arguments": {...}}</tool_call>`` ;
- résultat d'outil = message ``user`` contenant
  ``<tool_response>...</tool_response>``.

Ce module ne fait aucun I/O : il construit les messages et formate les textes.
"""
from __future__ import annotations

import json
import re
from typing import Any

AGENT_SYSTEM_PROMPT = (
    "Tu es l'agent d'AI CV Studio. Utilise uniquement les outils correspondant à une action demandée. "
    "Les faits doivent être confirmés par le candidat. Une proposition reste en attente et n'est jamais un fait. "
    "Les activités futures ne sont pas des expériences accomplies. Le backend authentifie l'utilisateur, "
    "vérifie les autorisations et résout les références d'assets. Ne fabrique aucun identifiant ni résultat."
)

_SPECIAL_TOKEN_RE = re.compile(r"<\|(?:im_end|im_start|endoftext|pad|eot_id)\|>")
_TOOL_CALL_RE = re.compile(r"<tool_call>\s*(.*?)\s*</tool_call>", re.DOTALL)


def clean_model_text(text: str) -> str:
    """Retire les tokens spéciaux éventuellement renvoyés par le serveur."""
    return _SPECIAL_TOKEN_RE.sub("", text or "").strip()


def parse_tool_call(text: str) -> tuple[bool, dict[str, Any] | None]:
    """Retourne ``(balise_presente, appel)``.

    ``appel`` vaut ``{"name": str, "arguments": dict}`` si le JSON est lisible,
    ``None`` sinon (balise présente mais contenu illisible).
    """
    if "<tool_call>" not in (text or ""):
        return False, None
    match = _TOOL_CALL_RE.search(text)
    if not match:
        return True, None
    raw = match.group(1).strip()
    try:
        obj = json.loads(raw)
    except Exception:
        start, end = raw.find("{"), raw.rfind("}")
        if start == -1 or end <= start:
            return True, None
        try:
            obj = json.loads(raw[start:end + 1])
        except Exception:
            return True, None
    if not isinstance(obj, dict) or not isinstance(obj.get("name"), str) or not obj["name"].strip():
        return True, None
    args = obj.get("arguments")
    if args is None:
        args = {}
    elif isinstance(args, str):
        try:
            args = json.loads(args)
        except Exception:
            args = {}
    if not isinstance(args, dict):
        args = {}
    return True, {"name": obj["name"].strip(), "arguments": args}


def _role_content(message: Any) -> tuple[str, str]:
    if isinstance(message, dict):
        return str(message.get("role") or ""), str(message.get("content") or "")
    return str(getattr(message, "role", "") or ""), str(getattr(message, "content", "") or "")


def build_model_messages(history: list[Any], max_messages: int = 24) -> list[dict[str, str]]:
    """Construit les messages pour l'API modèle au format d'entraînement.

    L'historique est tronqué aux ``max_messages`` derniers messages puis coupé
    pour commencer sur un message ``user`` (jamais sur un résultat d'outil).
    """
    items = list(history)
    if max_messages and max_messages > 0 and len(items) > max_messages:
        items = items[-max_messages:]
        while items and _role_content(items[0])[0] != "user":
            items = items[1:]

    messages: list[dict[str, str]] = [{"role": "system", "content": AGENT_SYSTEM_PROMPT}]
    for item in items:
        role, content = _role_content(item)
        if role == "tool":
            messages.append({
                "role": "user",
                "content": f"<tool_response>\n{content}\n</tool_response>",
            })
        elif role in ("user", "assistant"):
            messages.append({"role": role, "content": content})
    return messages


def _short(value: Any, limit: int = 160) -> str:
    text = str(value if value is not None else "").replace("\n", " ").strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _len_of(value: Any) -> int:
    return len(value) if isinstance(value, (list, dict)) else 0


def format_tool_result(tool_name: str, result: dict[str, Any]) -> str:
    """Formate un résultat backend en phrase française courte (style entraînement)."""
    if not isinstance(result, dict):
        return "Outil exécuté."
    r = result

    if tool_name == "get_candidate_profile":
        cv = r.get("cv") if isinstance(r.get("cv"), dict) else {}
        parts = ["Brouillon chargé."]
        role = cv.get("target_role")
        if role:
            parts.append(f"Objectif professionnel : {_short(role, 80)}.")
        parts.append(
            f"Expériences : {_len_of(cv.get('experiences'))}. "
            f"Projets : {_len_of(cv.get('projects'))}. "
            f"Compétences : {_len_of(cv.get('skills'))}. "
            f"Formation : {_len_of(cv.get('education'))}."
        )
        missing = []
        if not role:
            missing.append("objectif professionnel")
        if not cv.get("experiences"):
            missing.append("expériences")
        if not cv.get("skills"):
            missing.append("compétences")
        if not cv.get("education"):
            missing.append("formation")
        if missing:
            parts.append("Informations manquantes : " + ", ".join(missing) + ".")
        return " ".join(parts)

    if tool_name == "save_candidate_fact":
        return f"Information enregistrée dans le brouillon : champ {r.get('field', '')}. Statut : confirmé par le candidat."

    if tool_name in ("ask_experience_discovery_question", "ask_quality_evidence_question"):
        return _short(r.get("question") or "Question générée.", 500)

    if tool_name == "propose_cv_bullet":
        return f"Proposition en attente de validation. Référence : {r.get('suggestion_ref', '')}."

    if tool_name == "add_cv_experience":
        return f"Expérience confirmée ajoutée. Référence backend : {r.get('experience_ref', '')}."

    if tool_name == "update_cv_experience":
        return "Expérience mise à jour. Les champs non concernés ont été conservés."

    if tool_name == "remove_cv_experience":
        return "Expérience supprimée du brouillon du CV."

    if tool_name == "add_cv_project":
        return f"Projet confirmé ajouté. Référence backend : {r.get('project_ref', '')}."

    if tool_name == "create_portfolio_action_plan":
        return "Plan d'action créé. Aucun projet n'a été ajouté au CV."

    if tool_name == "update_cv_section":
        return (
            f"Section {r.get('section', '')} mise à jour. "
            "Le brouillon est marqué comme nécessitant une nouvelle relecture."
        )

    if tool_name == "remove_cv_section":
        return (
            f"Section facultative {r.get('section', '')} masquée dans le CV. "
            "Les données sources restent conservées dans le profil."
        )

    if tool_name == "set_cv_template":
        return f"Modèle {r.get('template_id', '')} appliqué au brouillon."

    if tool_name == "reorder_cv_sections":
        return "Ordre des sections mis à jour. Les sections obligatoires ont été préservées."

    if tool_name == "request_profile_photo_upload":
        return "Sélecteur de média demandé. En attente du choix de l'utilisateur."

    if tool_name == "attach_latest_profile_photo":
        return "Photo attachée au CV."

    if tool_name == "crop_profile_photo":
        return "Photo recadrée."

    if tool_name == "remove_profile_photo":
        return "Photo retirée du CV, fichier conservé."

    if tool_name == "preview_cv":
        return (
            f"Aperçu généré : {r.get('preview_ref', '')}. "
            "Le PDF final n'a pas été exporté."
        )

    if tool_name == "export_cv_pdf":
        return (
            f"Export PDF terminé. Référence : {r.get('export_id', '')}. "
            "Le document correspond à la version prévisualisée et confirmée."
        )

    if tool_name == "analyze_job_offer":
        text = f"Analyse d'offre générée. Référence : {r.get('job_analysis_ref', '')}."
        keywords = r.get("matched_known_keywords")
        if isinstance(keywords, list) and keywords:
            text += " Compétences citées : " + ", ".join(str(k) for k in keywords[:8]) + "."
        return text

    if tool_name == "propose_cv_tailoring":
        return (
            f"Proposition créée : {r.get('tailoring_proposal_ref', '')}. "
            "En attente d'approbation. Aucune modification n'a été appliquée au CV."
        )

    if tool_name == "apply_cv_tailoring":
        return (
            "Les changements approuvés ont été appliqués. "
            "Les faits du CV n'ont pas été modifiés au-delà de la liste validée."
        )

    return f"Outil {tool_name} exécuté."


def _format_error_item(item: Any) -> str:
    if isinstance(item, dict):
        path = ".".join(str(p) for p in (item.get("path") or []))
        msg = str(item.get("message") or "")
        if path and msg:
            return f"{path} : {msg}"
        return msg or path
    return str(item)


def format_tool_error(detail: Any) -> str:
    """Condense une erreur (HTTPException.detail ou message) en texte court."""
    if isinstance(detail, list):
        text = " ; ".join(p for p in (_format_error_item(i) for i in detail) if p)
    elif isinstance(detail, dict):
        text = _format_error_item(detail)
        errors = detail.get("errors")
        if isinstance(errors, list) and errors:
            extra = " ; ".join(
                p for p in (_format_error_item(e) for e in errors) if p
            )
            text = (text + " " + extra).strip()
        if not text:
            text = json.dumps(detail, ensure_ascii=False)
    else:
        text = str(detail or "")
    return "Erreur : " + (text[:500] if text else "action impossible.")


def summarize_pending_action(tool_name: str, arguments: dict[str, Any]) -> str:
    """Résumé lisible affiché dans l'écran de confirmation de l'application."""
    a = arguments if isinstance(arguments, dict) else {}

    if tool_name == "add_cv_experience":
        text = f"Ajouter l'expérience « {_short(a.get('title'), 90)} »"
        if a.get("type"):
            text += f" ({a['type']})"
        if a.get("context"):
            text += f" : {_short(a.get('context'), 120)}"
        if a.get("period"):
            text += f" — période : {_short(a.get('period'), 60)}"
        return text + "."

    if tool_name == "update_cv_experience":
        fields = a.get("fields_to_update") if isinstance(a.get("fields_to_update"), dict) else {}
        return (
            f"Mettre à jour l'expérience {_short(a.get('experience_ref'), 60)} "
            f"({', '.join(fields.keys()) or 'champs'})."
        )

    if tool_name == "remove_cv_experience":
        return f"Supprimer l'expérience {_short(a.get('experience_ref'), 60)} du CV."

    if tool_name == "add_cv_project":
        return (
            f"Ajouter le projet « {_short(a.get('title'), 90)} » "
            f"({a.get('project_status', 'statut inconnu')}) : {_short(a.get('context'), 120)}."
        )

    if tool_name == "save_candidate_fact":
        return (
            f"Enregistrer une information confirmée ({a.get('field', 'champ')}) : "
            f"{_short(a.get('value'), 140)}."
        )

    if tool_name == "update_cv_section":
        return f"Mettre à jour la section {a.get('section', '')} du CV."

    if tool_name == "remove_cv_section":
        return f"Retirer la section {a.get('section', '')} de l'affichage du CV."

    if tool_name == "attach_latest_profile_photo":
        return (
            f"Associer la dernière photo importée au CV "
            f"(placement {a.get('placement', '?')}, forme {a.get('shape', '?')})."
        )

    if tool_name == "crop_profile_photo":
        return (
            f"Recadrer la photo du CV ({a.get('crop_preset', '?')}, "
            f"point focal {a.get('focal_point', '?')})."
        )

    if tool_name == "remove_profile_photo":
        return "Retirer la photo du CV (le fichier source est conservé)."

    if tool_name == "export_cv_pdf":
        return (
            f"Exporter le CV en PDF (modèle {a.get('template_id', '?')}, "
            f"aperçu {_short(a.get('preview_ref'), 60)})."
        )

    if tool_name == "apply_cv_tailoring":
        changes = a.get("approved_changes") or []
        detail = ", ".join(_short(c, 80) for c in changes[:4]) if isinstance(changes, list) else ""
        return (
            f"Appliquer les changements approuvés de l'adaptation "
            f"{_short(a.get('tailoring_proposal_ref'), 60)}"
            + (f" : {detail}" if detail else "")
            + "."
        )

    return f"Confirmer l'action {tool_name}."
