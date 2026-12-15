#!/usr/bin/env python3
"""Importe les CV manquants de Cv_Dataset/files.zip dans les dérivés versionnables.

Les PDF bruts restent dans l'archive privée locale (dossier ignoré par Git).
Ce script produit uniquement :
- les lignes d'inventaire (hash, taille, pages, gabarit),
- les enregistrements anonymisés CVxxxxx,
- les chunks RAG anonymisés,
- les lignes metadata.csv en split rag_only,
- un rapport de corpus sans données personnelles.

Usage:
  python tools/import_cv_source_archive.py
  python tools/import_cv_source_archive.py --archive ../Cv_Dataset/files.zip
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import logging
import re
import zipfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"

logging.getLogger("pypdf").setLevel(logging.ERROR)


def read_jsonl(path: Path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()]


def write_jsonl(path: Path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")


def read_csv(path: Path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        return list(reader), list(reader.fieldnames or [])


def write_csv(path: Path, rows, fieldnames):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def cv_number(filename: str) -> int:
    match = re.search(r"cv_(\d+)_", filename)
    return int(match.group(1)) if match else 0


def cv_id(number: int) -> str:
    return f"CV{number:05d}"


def format_strengths(strengths):
    output = []
    for item in strengths or []:
        if isinstance(item, (list, tuple)) and len(item) >= 2:
            label, detail = str(item[0]).strip(), str(item[1]).strip()
            text = f"{label} : {detail}"
        else:
            text = str(item).strip()
        if text:
            if not text.endswith((".", "!", "?")):
                text += "."
            output.append(text)
    return output


def pdf_info(data: bytes, fallback_pages: int):
    pages = fallback_pages
    text_chars = 0
    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        pages = len(reader.pages)
        text_chars = sum(len((page.extract_text() or "")) for page in reader.pages)
    except Exception:
        pass
    return {
        "sha256": hashlib.sha256(data).hexdigest(),
        "pdf_bytes": len(data),
        "page_count": pages,
        "source_text_characters": text_chars,
    }


def label_to_anonymized(label: dict, info: dict):
    number = cv_number(label["file"])
    layout = label.get("layout") or "classique"
    photo = bool(label.get("photo"))
    template = f"{layout}_photo" if photo else layout
    strengths = format_strengths(label.get("strengths") or [])
    in_sidebar_or_columns = layout.startswith("barre_") or layout == "colonne_titres"

    skills = [
        {"category": str(category), "items": [str(item) for item in items]}
        for category, items in (label.get("skills") or {}).items()
    ]
    experience = [
        {
            "role": str(item.get("role") or ""),
            "period": str(item.get("dates") or ""),
            "scope": None,
            "responsibilities": [str(x) for x in item.get("bullets") or []],
        }
        for item in label.get("experience") or []
    ]
    achievement_lines = []
    for project in label.get("projects") or []:
        if project.get("name"):
            achievement_lines.append(str(project["name"]))
        if project.get("tech"):
            achievement_lines.append(str(project["tech"]))
        for bullet in project.get("bullets") or []:
            achievement_lines.append(f"• {bullet}")

    education = [
        {"qualification": str(item.get("degree") or ""), "period": str(item.get("years") or "")}
        for item in label.get("education") or []
    ]
    education_raw = []
    for item in label.get("education") or []:
        if item.get("degree"):
            education_raw.append(str(item["degree"]))
        school_years = " · ".join(str(item[k]) for k in ("school", "years") if item.get(k))
        if school_years:
            education_raw.append(school_years)

    languages = [
        {"language": str(item[0]), "level": str(item[1]) if len(item) > 1 else ""}
        for item in label.get("languages") or []
        if item
    ]
    interests = label.get("interests") or []

    return {
        "schema_version": "1.0.0",
        "cv_id": cv_id(number),
        "language": "fr",
        "profession": label.get("title") or "",
        "source": {
            "source_file_id": cv_id(number),
            "page_count": int(info["page_count"]),
            "template": template,
            "photo_variant": photo,
            "source_type": "professional_cv_reference",
        },
        "sections": {
            "professional_summary": label.get("summary") or "",
            "reasons_to_hire": [] if in_sidebar_or_columns else strengths,
            "key_strengths": strengths if in_sidebar_or_columns else [],
            "skills": skills,
            "experience": experience,
            "achievements_raw_lines": achievement_lines,
            "education": education,
            "education_raw_lines": education_raw,
            "certifications": [str(x) for x in label.get("certs") or []],
            "languages": languages,
            "interests": [", ".join(str(x) for x in interests) + "." if interests else ""],
            "work_method": [],
            "first_90_days_raw_lines": [],
            "situations_raw_lines": [],
            "continuous_learning": [],
            "commitments": [],
            "job_search_preferences_raw_lines": [],
            "other_sections": {},
        },
        "quality": {
            "has_summary": bool(label.get("summary")),
            "has_skills": bool(skills),
            "has_experience_section": bool(experience),
            "parsed_experience_entries": len(experience),
            "has_education": bool(education),
            "has_certifications": bool(label.get("certs")),
            "has_languages": bool(languages),
            "source_text_characters": int(info.get("source_text_characters") or 0),
        },
    }


def rag_chunks_for_record(record: dict):
    cv = record["cv_id"]
    profession = record.get("profession") or ""
    sections = record.get("sections") or {}
    chunks = []
    seq = 0

    def add(section, subtype, content):
        nonlocal seq
        content = re.sub(r"\s+", " ", str(content or "")).strip()
        if not content:
            return
        seq += 1
        section_key = section.upper()
        chunks.append({
            "document_id": f"RAG-{cv}-{section_key}-{seq:02d}",
            "source_cv_id": cv,
            "source_type": "professional_cv_reference",
            "language": "fr",
            "profession": profession,
            "section": section,
            "subtype": subtype,
            "content": content,
            "contains_personal_contact_data": False,
        })

    add("professional_summary", None, sections.get("professional_summary"))
    strengths = sections.get("key_strengths") or sections.get("reasons_to_hire") or []
    if strengths:
        add("key_strengths", None, "; ".join(str(x) for x in strengths))
    for skill in sections.get("skills") or []:
        category = str(skill.get("category") or "")
        items = [str(x) for x in skill.get("items") or [] if str(x).strip()]
        if category and items:
            add("skills", category, f"{category}: {'; '.join(items)}")
    for idx, entry in enumerate(sections.get("experience") or [], start=1):
        bullets = " ".join(str(x) for x in entry.get("responsibilities") or [])
        add("experience", f"experience_{idx}", f"Poste : {entry.get('role') or ''}. Réalisations : {bullets}")
    lines = sections.get("achievements_raw_lines") or []
    if lines:
        add("achievements", None, " ".join(str(x) for x in lines))
    certs = sections.get("certifications") or []
    if certs:
        add("certifications", None, "Certifications mentionnées : " + "; ".join(str(x) for x in certs))
    return chunks


def layout_detection(layout: str) -> str:
    if layout == "barre_gauche":
        return "left_sidebar"
    if layout == "barre_droite":
        return "right_sidebar"
    return "single"


def update_manifest(changed_paths: list[str]):
    manifest_path = ROOT / "MANIFEST.json"
    if not manifest_path.exists():
        return
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    by_path = {entry.get("path"): entry for entry in manifest.get("files", [])}
    for relative in changed_paths:
        if relative not in by_path:
            continue
        path = ROOT / relative
        if not path.exists():
            continue
        data = path.read_bytes()
        by_path[relative]["size_bytes"] = len(data)
        by_path[relative]["sha256"] = hashlib.sha256(data).hexdigest()
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", default=str(ROOT.parent / "Cv_Dataset" / "files.zip"))
    args = parser.parse_args()

    archive = Path(args.archive)
    if not archive.exists():
        raise SystemExit(f"Archive introuvable : {archive}")

    outer = zipfile.ZipFile(archive)
    sources = zipfile.ZipFile(io.BytesIO(outer.read("sources_et_index.zip")))
    labels = [
        json.loads(line)
        for line in io.TextIOWrapper(io.BytesIO(sources.read("labels.jsonl")), encoding="utf-8")
        if line.strip()
    ]
    labels_by_file = {label["file"]: label for label in labels}

    inventory, inventory_fields = read_csv(DATA / "cv_source_inventory.csv")
    anonymized = read_jsonl(DATA / "cv_training_anonymized.jsonl")
    rag_rows = read_jsonl(DATA / "rag" / "cv_rag_documents.jsonl")
    metadata, metadata_fields = read_csv(DATA / "cv_generation" / "metadata.csv")

    existing_ids = {row["cv_id"] for row in anonymized}
    inventory_by_id = {row["cv_id"]: row for row in inventory}
    missing_labels = [
        label for label in labels
        if cv_id(cv_number(label["file"])) not in existing_ids
    ]
    missing_by_file = {label["file"]: label for label in missing_labels}

    pdf_infos: dict[str, dict] = {}
    batch_by_file: dict[str, str] = {}
    if missing_by_file:
        for outer_name in outer.namelist():
            if not outer_name.endswith(".zip") or outer_name == "sources_et_index.zip":
                continue
            nested = zipfile.ZipFile(io.BytesIO(outer.read(outer_name)))
            for filename in nested.namelist():
                if filename not in missing_by_file or filename in pdf_infos:
                    continue
                label = missing_by_file[filename]
                data = nested.read(filename)
                pdf_infos[filename] = pdf_info(data, int(label.get("pages") or 0))
                batch_by_file[filename] = outer_name

    new_records = []
    new_inventory = []
    new_metadata = []
    new_chunks = []

    for label in sorted(missing_labels, key=lambda item: cv_number(item["file"])):
        filename = label["file"]
        number = cv_number(filename)
        this_cv_id = cv_id(number)
        info = pdf_infos.get(filename)
        if info is None:
            raise SystemExit(f"PDF manquant dans l'archive pour {filename}")
        layout = label.get("layout") or "classique"
        photo = bool(label.get("photo"))
        template = f"{layout}_photo" if photo else layout

        if this_cv_id not in inventory_by_id:
            new_inventory.append({
                "cv_id": this_cv_id,
                "source_filename": filename,
                "source_batch": batch_by_file.get(filename, ""),
                "sha256": info["sha256"],
                "page_count": str(info["page_count"]),
                "pdf_bytes": str(info["pdf_bytes"]),
                "template": template,
                "photo_variant": str(photo),
                "layout_detection": layout_detection(layout),
                "professional_title": label.get("title") or "",
                "has_summary": str(bool(label.get("summary"))),
                "has_skills": str(bool(label.get("skills"))),
                "experience_count": str(len(label.get("experience") or [])),
                "education_count": str(len(label.get("education") or [])),
                "certification_count": str(len(label.get("certs") or [])),
                "language_count": str(len(label.get("languages") or [])),
            })

        record = label_to_anonymized(label, info)
        new_records.append(record)
        new_chunks.extend(rag_chunks_for_record(record))
        new_metadata.append({
            "example_id": f"RAGONLY-{this_cv_id}",
            "cv_id": this_cv_id,
            "split": "rag_only",
            "task": "reference_only",
            "source_type": "professional_cv_reference",
            "requires_human_review": "True",
        })

    all_anonymized = sorted(anonymized + new_records, key=lambda row: row["cv_id"])
    all_inventory = sorted(inventory + new_inventory, key=lambda row: row["cv_id"])
    all_rag = rag_rows + new_chunks
    # metadata existante puis ajouts triés par cv_id final
    all_metadata = metadata + new_metadata

    write_jsonl(DATA / "cv_training_anonymized.jsonl", all_anonymized)
    write_jsonl(DATA / "rag" / "cv_rag_documents.jsonl", all_rag)
    write_csv(DATA / "cv_source_inventory.csv", all_inventory, inventory_fields)
    write_csv(DATA / "cv_generation" / "metadata.csv", all_metadata, metadata_fields)

    rag_meta_path = DATA / "rag" / "rag_metadata.json"
    rag_meta = json.loads(rag_meta_path.read_text(encoding="utf-8")) if rag_meta_path.exists() else {}
    rag_meta.update({
        "chunk_count": len(all_rag),
        "source_cv_count": len(all_anonymized),
        "source_cv_range": [all_anonymized[0]["cv_id"], all_anonymized[-1]["cv_id"]] if all_anonymized else [],
        "backend_search": "BM25 lexical dans ai_cv_studio_backend/app/rag_service.py (/v1/rag/search)",
    })
    rag_meta_path.write_text(json.dumps(rag_meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    changed_paths = [
        "README.md",
        "data/cv_training_anonymized.jsonl",
        "data/cv_source_inventory.csv",
        "data/rag/cv_rag_documents.jsonl",
        "data/rag/rag_metadata.json",
        "data/cv_generation/metadata.csv",
        "docs/data_dictionary.json",
        "docs/quality_metrics.csv",
    ]
    update_manifest(changed_paths)

    report = {
        "source_archive": archive.name,
        "source_labels": len(labels),
        "existing_before": len(anonymized),
        "added": len(new_records),
        "total_anonymized": len(all_anonymized),
        "rag_chunks_added": len(new_chunks),
        "rag_chunks_total": len(all_rag),
        "layouts": dict(Counter(row["template"].removesuffix("_photo") for row in all_inventory)),
        "pages": dict(Counter(row["page_count"] for row in all_inventory)),
        "photo_variant_count": sum(1 for row in all_inventory if row["photo_variant"] == "True"),
        "raw_pdfs_versioned": False,
        "note": "Les PDF bruts restent dans Cv_Dataset/ (ignoré par Git) ; seuls les dérivés anonymisés et les hashes d'inventaire sont versionnés.",
    }
    report_path = ROOT / "docs" / "corpus_source_cvdata_report.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
