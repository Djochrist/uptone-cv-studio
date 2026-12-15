#!/usr/bin/env python3
"""Génère des exemples SFT tool-agent v3 valides, dédupliqués et équilibrés.

Les arguments sont systématiquement nettoyés contre tool_definitions_v3.json
(champs interdits, enums, champs requis) puis validés avant écriture.

Usage:
  python tools/generate_tool_agent_examples.py --target-total 1000
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
from collections import Counter, defaultdict
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
V3 = ROOT / "data" / "tool_agent_v3"
DEF_PATH = V3 / "tool_definitions_v3.json"
TOOL_DEFS = json.loads(DEF_PATH.read_text(encoding="utf-8"))
TOOL_BY_NAME = {item["name"]: item for item in TOOL_DEFS}
VALIDATORS = {
    name: Draft202012Validator(item["parameters"])
    for name, item in TOOL_BY_NAME.items()
}

SYSTEM = (
    "Tu es l'agent d'AI CV Studio. Utilise uniquement les outils correspondant à une action demandée. "
    "Les faits doivent être confirmés par le candidat. Une proposition reste en attente et n'est jamais un fait. "
    "Les activités futures ne sont pas des expériences accomplies. Le backend authentifie l'utilisateur, "
    "vérifie les autorisations et résout les références d'assets. Ne fabrique aucun identifiant ni résultat."
)


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def key_of(messages):
    prompt = next((m.get("content", "") for m in messages if m.get("role") == "user"), "")
    calls = []
    for message in messages:
        for call in message.get("tool_calls") or []:
            calls.append((call["function"]["name"], call["function"]["arguments"]))
    return (norm(prompt).lower(), tuple(calls))


def load_jsonl(path: Path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()]


def save_jsonl(path: Path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def clean_args(tool_name: str, args: dict) -> dict:
    """Mappe les anciennes clés/valeurs vers le contrat v3 et supprime les extras."""
    args = dict(args)

    # Renommages de confirmation selon l'outil.
    if "candidate_confirmed" in args and tool_name in {"remove_cv_experience", "remove_cv_section", "remove_profile_photo"}:
        args.setdefault("confirmed_by_user", args.pop("candidate_confirmed"))
    if "candidate_confirmed" in args and tool_name == "update_cv_section":
        args.setdefault("candidate_approved", args.pop("candidate_confirmed"))
    if "candidate_confirmed" in args and tool_name == "crop_profile_photo":
        args.setdefault("user_approved", args.pop("candidate_confirmed"))
    if tool_name == "request_profile_photo_upload":
        if "upload_source" in args:
            args.setdefault("source", args.pop("upload_source"))
        if args.get("purpose") == "profile_photo":
            args["purpose"] = "cv_profile_photo"
    if tool_name == "crop_profile_photo":
        args.setdefault("focal_point", "center")
        if args.get("crop_preset") == "cv_headshot":
            args["crop_preset"] = "portrait_4_5"
    if tool_name == "update_cv_section" and args.get("section") == "summary":
        args["section"] = "professional_summary"
    if tool_name == "save_candidate_fact":
        field_map = {
            "professional_title": "target_role",
            "headline": "target_role",
            "summary": "preference",
            "interest": "preference",
            "interests": "preference",
            "location": "preference",
            "email": "contact",
            "phone": "contact",
        }
        if args.get("field") in field_map:
            args["field"] = field_map[args["field"]]
    if tool_name == "ask_quality_evidence_question" and args.get("quality") in {"rigor", "rigour", "rigueur"}:
        args["quality"] = "attention_to_detail"

    schema = TOOL_BY_NAME.get(tool_name, {}).get("parameters", {})
    properties = schema.get("properties") or {}
    if schema.get("additionalProperties") is False:
        args = {key: value for key, value in args.items() if key in properties}

    # enums génériques : retirer une valeur hors enum plutôt que l'écrire.
    for key, prop_schema in properties.items():
        enum = prop_schema.get("enum") if isinstance(prop_schema, dict) else None
        if enum and key in args and args[key] not in enum:
            return {}

    # Valeurs const booléennes attendues par les schémas.
    for key, prop_schema in properties.items():
        if isinstance(prop_schema, dict) and "const" in prop_schema and key in args:
            args[key] = prop_schema["const"]
    return args


def make_example(example_id, tool_name, user, args, tool_result, assistant_after="Action effectuée."):
    args = clean_args(tool_name, args)
    call_id = f"call_{hashlib.md5(example_id.encode()).hexdigest()[:10]}"
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": user},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [{
                "id": call_id,
                "type": "function",
                "function": {
                    "name": tool_name,
                    "arguments": json.dumps(args, ensure_ascii=False, separators=(",", ":")),
                },
            }],
        },
        {"role": "tool", "tool_call_id": call_id, "name": tool_name, "content": tool_result},
        {"role": "assistant", "content": assistant_after},
    ]
    return {
        "schema_version": "1.2",
        "example_id": example_id,
        "task": "tool_use",
        "tool_name": tool_name,
        "tool_arguments": args,
        "source_type": "synthetic_curated",
        "requires_backend_validation": True,
        "messages": messages,
    }


ROLES = [
    "développeur web junior", "data analyst junior", "assistant marketing", "comptable", "infirmier",
    "technicien support", "chef de projet junior", "designer graphique", "community manager", "agent logistique",
]
TEMPLATES = ["classique", "colonne_titres", "barre_gauche", "barre_droite", "bandeau", "chronologie", "encadre", "lisere"]


def build_cases():
    cases = []

    def add(tool, user, args, result, after="Action effectuée."):
        cases.append((tool, user, args, result, after))

    for prompt in [
        "Montre-moi les informations déjà renseignées dans mon CV.",
        "Peux-tu afficher mon profil candidat actuel ?",
        "J'aimerais voir ce qui est déjà dans mon brouillon.",
        "Affiche mon CV actuel pour que je vérifie.",
        "Quel est l'état de mon profil pour l'instant ?",
        "Récupère les informations que j'ai déjà confirmées dans mon brouillon.",
        "Liste ce qui est déjà présent dans mon CV.",
        "Ouvre mon profil candidat et résume les sections remplies.",
        "Je veux relire mon brouillon avant de continuer.",
        "Quelles informations sont déjà enregistrées pour mon CV ?",
        "Charge mon brouillon actuel et montre-moi son contenu.",
        "Affiche les faits, compétences et expériences déjà saisis.",
        "Peux-tu me rappeler ce que contient déjà mon CV ?",
        "Montre les sections remplies et celles qui manquent encore.",
        "Récupère mon profil actuel pour que je le vérifie.",
    ] * 2:
        add("get_candidate_profile", prompt, {}, "Brouillon chargé.", "Voici les informations actuellement enregistrées.")

    facts = [
        ("target_role", "Développeur web junior", "Ajoute mon titre professionnel : Développeur web junior."),
        ("target_role", "Data analyst junior", "Mon titre professionnel est Data analyst junior."),
        ("preference", "Professionnel motivé, avec des projets académiques concrets.", "Ajoute cette préférence de présentation : professionnel motivé, avec des projets concrets."),
        ("skill", "Python", "Ajoute la compétence Python."),
        ("skill", "Excel", "Ajoute Excel à mes compétences."),
        ("skill", "Communication", "Ajoute la compétence Communication."),
        ("language", "Français", "Ajoute le français comme langue."),
        ("language", "Anglais", "Ajoute l'anglais comme langue."),
        ("preference", "Lecture", "Ajoute la lecture dans mes centres d'intérêt."),
        ("preference", "Dakar", "Ma localisation est Dakar."),
        ("contact", "candidat@example.com", "Ajoute mon email candidat@example.com, je confirme."),
        ("contact", "+221770000000", "Ajoute mon numéro +221770000000, je confirme."),
        ("education", "Licence en informatique", "Ajoute ma formation : Licence en informatique."),
        ("certification", "Google Data Analytics", "Ajoute ma certification Google Data Analytics."),
        ("experience_fact", "Stage de deux mois en développement web", "Ajoute ce fait d'expérience confirmé : stage de deux mois en développement web."),
        ("project_fact", "Application de suivi livrée en 2025", "Ajoute ce fait de projet confirmé : application de suivi livrée en 2025."),
        ("date", "Disponible à partir de septembre 2026", "Ajoute cette disponibilité confirmée : à partir de septembre 2026."),
    ]
    for field, value, prompt in facts * 3:
        add("save_candidate_fact", prompt, {"field": field, "value": value, "candidate_confirmed": True},
            "Fait confirmé enregistré.", "C'est noté, j'ai enregistré cette information confirmée.")

    categories = [
        "academic_project", "practical_lab", "thesis_research", "personal_project", "volunteering",
        "student_leadership", "peer_tutoring", "informal_family_activity", "independent_mission",
        "competition", "open_source", "informal_service", "content_creation", "sports_leadership",
        "self_learning", "internship",
    ]
    for category in categories:
        for role in ROLES[:8]:
            add("ask_experience_discovery_question",
                f"Je n'ai pas beaucoup d'expérience. Aide-moi à identifier une expérience utile pour un poste de {role}.",
                {"experience_category": category, "target_role": role, "known_context": "Peu d'expérience formelle"},
                "Question de découverte générée.", "Je peux vous aider à identifier une expérience pertinente.")

    qualities = [
        "organization", "problem_solving", "teamwork", "communication", "adaptability",
        "attention_to_detail", "autonomy", "initiative", "reliability", "time_management",
        "customer_orientation", "coordination", "perseverance", "conflict_resolution", "learning_agility",
    ]
    for quality in qualities:
        label = "la rigueur" if quality == "attention_to_detail" else quality
        for role in ROLES[:6]:
            add("ask_quality_evidence_question",
                f"Comment prouver {label} pour un poste de {role} ?",
                {"quality": quality, "target_role": role, "known_context": "Profil junior"},
                "Question de preuve générée.", "Voici une question pour obtenir un exemple concret.")

    for role in ROLES:
        for _ in range(4):
            add("propose_cv_bullet",
                f"Propose une formulation CV pour mon expérience en {role}, à partir de ma contribution confirmée : j'ai organisé les tâches et suivi les résultats.",
                {
                    "source_fact": "J'ai organisé les tâches et suivi les résultats.",
                    "target_role": role,
                    "proposed_bullet": "Organisation des tâches et suivi des résultats d'un projet en équipe.",
                    "verification_questions": ["Quel était le contexte ?", "Quel résultat concret avez-vous obtenu ?"],
                    "status": "suggestion_pending_confirmation",
                },
                "Proposition en attente de validation.", "Je vous propose cette formulation, sans l'ajouter avant votre validation.")

    for role in ROLES:
        for index in range(4):
            add("add_cv_experience",
                f"Ajoute cette expérience confirmée : projet académique en {role}, j'ai organisé les tâches et suivi les livrables en 2024.",
                {
                    "type": "academic_project",
                    "title": f"Projet académique {role} {index + 1}",
                    "context": "Projet réalisé en équipe",
                    "period": "2024",
                    "personal_contribution": ["Organisation des tâches", "Suivi des livrables"],
                    "tools_confirmed": ["Excel"],
                    "outcomes_confirmed": ["Projet livré dans les délais"],
                    "candidate_confirmed": True,
                },
                "Expérience confirmée ajoutée.", "J'ai ajouté cette expérience confirmée à votre brouillon.")

    for index in range(30):
        add("update_cv_experience",
            f"Mets à jour l'expérience {index + 1} avec cette contribution confirmée : suivi des livrables.",
            {
                "experience_ref": f"exp_{index + 1}",
                "fields_to_update": {"personal_contribution": ["Suivi des livrables"]},
                "candidate_confirmed": True,
            },
            "Expérience mise à jour.", "La mise à jour a été appliquée.")

    for index in range(30):
        add("remove_cv_experience",
            f"Supprime l'expérience {index + 1}, je confirme.",
            {"experience_ref": f"exp_{index + 1}", "confirmed_by_user": True},
            "Expérience supprimée.", "L'expérience a été supprimée après confirmation.")

    for index in range(30):
        add("add_cv_project",
            f"Ajoute mon projet personnel {index + 1} terminé en 2025 : prototype fonctionnel réalisé.",
            {
                "title": f"Projet personnel {index + 1}",
                "project_status": "completed",
                "context": "Projet personnel pratique",
                "personal_contribution": ["Conception", "Réalisation"],
                "tools_confirmed": ["Python"],
                "deliverables_confirmed": ["Prototype fonctionnel"],
                "candidate_confirmed": True,
            },
            "Projet confirmé ajouté.", "Projet ajouté au brouillon.")

    for role in ROLES:
        for _ in range(3):
            add("create_portfolio_action_plan",
                f"Aide-moi à créer un plan portfolio pour progresser vers le poste de {role}.",
                {
                    "target_role": role,
                    "project_idea": "Projet personnel concret avec livrable public",
                    "deliverables": ["Prototype publiable", "Documentation courte", "Présentation des résultats"],
                    "steps": ["Choisir le sujet", "Construire un prototype", "Documenter", "Présenter"],
                },
                "Plan proposé, sans modification du CV.", "Voici un plan d'action proposé ; ce n'est pas encore une expérience réalisée.")

    sections = {
        "professional_summary": "Professionnel motivé, rigoureux et orienté résultats.",
        "skills": "Python, Excel, communication",
        "experience": "Expériences présentées avec des contributions concrètes.",
        "projects": "Projets personnels terminés et documentés.",
        "education": "Licence en gestion, 2024.",
        "certifications": "Certification bureautique confirmée.",
        "languages": "Français courant, anglais B1.",
        "volunteering": "Bénévolat hebdomadaire confirmé.",
        "interests": "Lecture, sport et musique.",
    }
    for section, content in sections.items():
        for _ in range(4):
            add("update_cv_section",
                f"Mets à jour la section {section} avec ce contenu confirmé : {content}",
                {"section": section, "content": content, "candidate_approved": True},
                "Section mise à jour.", "Section mise à jour.")

    for section in ["professional_summary", "skills", "projects", "certifications", "languages", "volunteering", "interests"]:
        for _ in range(5):
            add("remove_cv_section",
                f"Retire la section {section} de l'affichage du CV, je confirme.",
                {"section": section, "confirmed_by_user": True},
                "Section retirée de l'affichage.", "Section retirée de l'affichage après confirmation.")

    for template in TEMPLATES:
        for _ in range(4):
            add("set_cv_template",
                f"Utilise le modèle {template} pour mon CV, je confirme.",
                {"template_id": template},
                "Modèle appliqué.", f"Le modèle {template} a été appliqué.")

    orders = [
        ["professional_summary", "skills", "experience", "education", "projects", "languages"],
        ["professional_summary", "skills", "experience", "projects", "education", "certifications", "languages"],
        ["professional_summary", "skills", "education", "experience", "projects", "languages"],
        ["professional_summary", "experience", "education", "skills", "projects", "languages"],
        ["skills", "professional_summary", "experience", "education", "projects", "languages"],
        ["professional_summary", "education", "skills", "experience", "projects", "certifications", "languages"],
        ["professional_summary", "experience", "projects", "skills", "education", "languages"],
        ["professional_summary", "projects", "experience", "skills", "education", "certifications", "languages"],
        ["professional_summary", "skills", "projects", "experience", "education", "languages"],
        ["professional_summary", "skills", "experience", "volunteering", "projects", "education", "languages"],
    ]
    specific_prompts = {
        tuple(orders[0]): "Pour ce CV, mets les compétences juste après le profil et avant les expériences.",
        tuple(orders[1]): "Pour ce CV, mets les compétences juste après le profil et avant les expériences.",
    }
    for order in orders:
        prompt = specific_prompts.get(
            tuple(order),
            "Réorganise les sections de mon CV dans cet ordre confirmé : " + ", ".join(order) + ".",
        )
        for _ in range(3):
            add("reorder_cv_sections",
                prompt,
                {"section_order": order},
                "Ordre des sections mis à jour.", "L'ordre des sections a été mis à jour.")

    for source in ["gallery", "camera", "file_picker"]:
        for prompt in [
            f"Je veux importer une photo de profil depuis {source}.",
            f"Ouvre le sélecteur pour choisir une photo depuis {source}.",
            f"Je vais ajouter une photo de profil via {source}.",
            f"Permets-moi de téléverser une photo depuis {source}.",
        ]:
            add("request_profile_photo_upload",
                prompt,
                {"source": source, "purpose": "cv_profile_photo"},
                "Sélecteur de média demandé.", "Vous pouvez choisir une photo ; elle n'est pas encore téléversée.")

    for placement in ["top_left", "top_right", "sidebar"]:
        for shape in ["circle", "square", "rounded"]:
            for _ in range(4):
                add("attach_latest_profile_photo",
                    f"Ajoute la photo que je viens d'importer, en {placement} avec une forme {shape}, je confirme.",
                    {"placement": placement, "shape": shape},
                    "Photo attachée au CV.", "Photo ajoutée au CV.")

    for preset in ["square", "portrait_4_5", "circle", "original"]:
        for focal in ["center", "top", "face_center"]:
            for _ in range(3):
                add("crop_profile_photo",
                    f"Recadre ma photo en preset {preset}, point focal {focal}, je confirme.",
                    {"crop_preset": preset, "focal_point": focal, "user_approved": True},
                    "Photo recadrée.", "Photo recadrée.")

    for prompt in [
        "Retire ma photo du CV, mais conserve le fichier dans mes médias, je confirme.",
        "Enlève la photo de profil de mon CV tout en gardant le fichier importé.",
        "Supprime l'affichage de ma photo sur le CV, sans effacer le fichier source.",
        "Je ne veux plus de photo sur mon CV, mais je garde l'image dans mes médias.",
        "Détache ma photo du CV après confirmation, sans la supprimer définitivement.",
        "Masque ma photo dans le CV final, le fichier reste conservé.",
        "Retire la photo actuelle du CV, je confirme cette action.",
        "Je confirme le retrait de la photo du CV, mais pas sa suppression.",
    ]:
        add("remove_profile_photo",
            prompt,
            {"confirmed_by_user": True},
            "Photo retirée du CV, fichier conservé.", "La photo a été retirée du CV.")

    for template in TEMPLATES:
        for device in ["mobile", "desktop", "print"]:
            for _ in range(2):
                add("preview_cv",
                    "Génère un aperçu de mon CV.",
                    {"template_id": template, "preview_device": device, "include_photo": False},
                    "Aperçu généré.", "Aperçu généré.")

    for template in TEMPLATES:
        for prompt in [
            "J'ai vérifié l'aperçu et je confirme l'exportation de cette version en PDF.",
            "L'aperçu me convient, exporte cette version de mon CV en PDF.",
            "Je valide l'aperçu affiché : génère le PDF final avec ce modèle.",
        ]:
            add("export_cv_pdf",
                prompt,
                {"template_id": template, "preview_ref": "preview_confirmed", "confirmed_by_user": True},
                "Export PDF prêt.", "Le PDF est prêt.")

    for role in ROLES:
        for _ in range(3):
            add("analyze_job_offer",
                f"Analyse cette offre pour le poste de {role}.",
                {
                    "offer_text": f"Nous recherchons un {role} motivé et rigoureux, avec de bonnes capacités de communication et d'organisation.",
                    "target_role": role,
                    "target_language": "fr",
                },
                "Analyse d'offre générée.", "J'ai analysé l'offre à partir du texte fourni.")

    for role in ROLES:
        for _ in range(3):
            add("propose_cv_tailoring",
                f"Propose une adaptation de mon CV pour le poste de {role}, sans inventer de fait.",
                {
                    "job_analysis_ref": "job_analysis_confirmed",
                    "changes_proposed": ["Mettre en avant les compétences confirmées correspondantes au poste."],
                    "facts_to_confirm": ["Confirmer les résultats chiffrés avant modification."],
                    "status": "pending_candidate_approval",
                },
                "Proposition d'adaptation en attente.", "Voici une proposition ; elle ne modifie pas encore le CV.")

    for role in ROLES:
        for _ in range(3):
            add("apply_cv_tailoring",
                f"Applique la proposition d'adaptation pour {role}, je confirme.",
                {
                    "tailoring_proposal_ref": "tailoring_prop_confirmed",
                    "approved_changes": ["Mettre en avant les compétences confirmées correspondantes au poste."],
                    "approved_by_user": True,
                },
                "Adaptation approuvée.", "L'adaptation approuvée a été appliquée.")

    return cases


def variant_user(user: str, tool_name: str, variant: int) -> str:
    if variant == 0:
        return user
    read_only = {"get_candidate_profile", "preview_cv", "analyze_job_offer", "create_portfolio_action_plan"}
    proposals = {"propose_cv_bullet", "propose_cv_tailoring", "ask_experience_discovery_question", "ask_quality_evidence_question"}
    if tool_name in read_only:
        prefixes = ["Sur mon brouillon actuel, ", "Dans mon CV actuel, "]
    elif tool_name in proposals:
        prefixes = ["À partir de mes informations confirmées, ", "Sans inventer de fait, "]
    else:
        prefixes = ["Je confirme : ", "Après vérification, "]
    prefix = prefixes[(variant - 1) % len(prefixes)]
    lowered = user[:1].lower() + user[1:] if user else user
    return prefix + lowered


def build_examples(target_total=1000):
    existing = []
    for split in ("train", "validation", "test"):
        existing.extend(load_jsonl(V3 / f"all_examples_{split}.jsonl"))

    # La base historique contient des doublons prompt+appel entre splits ;
    # on la déduplique avant d'ajouter le complément, pour viser 1000 tâches uniques.
    seen: set = set()
    unique_existing = []
    for row in existing:
        key = key_of(row["messages"])
        if key in seen:
            continue
        seen.add(key)
        unique_existing.append(row)
    existing = unique_existing
    counters: Counter = Counter()
    for row in existing:
        tool_name = row.get("tool_name")
        if not tool_name:
            continue
        counters[tool_name] += 1
        match = re.search(r"-(\d+)$", str(row.get("example_id") or ""))
        if match:
            counters[tool_name] = max(counters[tool_name], int(match.group(1)))
    generated_by_tool: dict[str, list[dict]] = defaultdict(list)
    invalid = 0

    for tool_name, user, args, result, after in build_cases():
        for variant in range(3):
            counters[tool_name] += 1
            example_id = f"TOOLV3-GEN-{tool_name.upper()}-{counters[tool_name]:04d}"
            row = make_example(
                example_id,
                tool_name,
                variant_user(user, tool_name, variant),
                args,
                result,
                after,
            )
            errors = list(VALIDATORS[tool_name].iter_errors(row["tool_arguments"]))
            if errors:
                invalid += 1
                continue
            key = key_of(row["messages"])
            if key in seen:
                continue
            seen.add(key)
            generated_by_tool[tool_name].append(row)

    selected: list[dict] = []
    tool_order = [item["name"] for item in TOOL_DEFS]
    while len(existing) + len(selected) < target_total:
        progressed = False
        for tool_name in tool_order:
            if len(existing) + len(selected) >= target_total:
                break
            queue = generated_by_tool.get(tool_name) or []
            if queue:
                selected.append(queue.pop(0))
                progressed = True
        if not progressed:
            break

    all_rows = existing + selected
    return all_rows, len(existing), len(selected), invalid


def split_rows(rows):
    by_tool = defaultdict(list)
    for row in rows:
        by_tool[row.get("tool_name") or "__no_tool__"].append(row)

    train, validation, test = [], [], []
    rng = random.Random(42)
    for tool_name in sorted(by_tool):
        items = list(by_tool[tool_name])
        rng.shuffle(items)
        n = len(items)
        if n < 5:
            train.extend(items)
            continue
        n_test = max(1, round(n * 0.1))
        n_validation = max(1, round(n * 0.1))
        if n_test + n_validation >= n:
            n_test = max(0, n // 10)
            n_validation = max(0, n // 10)
        test.extend(items[:n_test])
        validation.extend(items[n_test:n_test + n_validation])
        train.extend(items[n_test + n_validation:])

    def dedupe(sequence):
        seen = set()
        output = []
        for row in sequence:
            key = key_of(row["messages"])
            if key in seen:
                continue
            seen.add(key)
            output.append(row)
        return output

    train, validation, test = dedupe(train), dedupe(validation), dedupe(test)
    train_keys = {key_of(row["messages"]) for row in train}
    validation = [row for row in validation if key_of(row["messages"]) not in train_keys]
    validation_keys = {key_of(row["messages"]) for row in validation}
    test = [row for row in test if key_of(row["messages"]) not in (train_keys | validation_keys)]
    return train, validation, test


def write_split(split_name, rows):
    save_jsonl(V3 / f"all_examples_{split_name}.jsonl", rows)
    save_jsonl(V3 / f"sft_{split_name}.jsonl", [{"messages": row["messages"]} for row in rows])
    save_jsonl(
        V3 / f"sft_{split_name}_metadata.jsonl",
        [
            {
                "example_id": row.get("example_id"),
                "tool_name": row.get("tool_name"),
                "task": row.get("task"),
                "source_type": row.get("source_type"),
            }
            for row in rows
        ],
    )


def update_manifests(train, validation, test):
    manifest_path = ROOT / "MANIFEST_V1_2.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["sft_split_counts"] = {
            "train": len(train),
            "validation": len(validation),
            "test": len(test),
        }
        manifest["positive_examples"] = len(train) + len(validation) + len(test)
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    targets = [p for p in sorted(V3.rglob("*")) if p.is_file()]
    for name in ["MANIFEST_V1_2.json", "README_V1_2.md", "RAPPORT_V1_2.md", "QUICKSTART_V1_1.md"]:
        candidate = ROOT / name
        if candidate.exists():
            targets.append(candidate)

    entries = []
    seen = set()
    for path in targets:
        relative = path.relative_to(ROOT).as_posix()
        if relative in seen or relative == "MANIFEST_V1_2_HASHES.json":
            continue
        seen.add(relative)
        entries.append(
            {
                "path": relative,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "bytes": path.stat().st_size,
            }
        )
    hashes = {
        "version": "1.2",
        "type": "file_hash_manifest",
        "file_count": len(entries),
        "files": entries,
    }
    (ROOT / "MANIFEST_V1_2_HASHES.json").write_text(
        json.dumps(hashes, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--target-total", type=int, default=1000)
    args = parser.parse_args()

    rows, before, added, invalid = build_examples(args.target_total)
    train, validation, test = split_rows(rows)
    for split, split_rows_data in [("train", train), ("validation", validation), ("test", test)]:
        write_split(split, split_rows_data)
    update_manifests(train, validation, test)

    counts = Counter(row.get("tool_name") for row in train + validation + test if row.get("tool_name"))
    print(f"existing={before} added={added} invalid_skipped={invalid} total={len(train) + len(validation) + len(test)}")
    print(f"splits train={len(train)} validation={len(validation)} test={len(test)}")
    print(f"tools_with_examples={len(counts)} min_per_tool={min(counts.values()) if counts else 0}")


if __name__ == "__main__":
    main()
