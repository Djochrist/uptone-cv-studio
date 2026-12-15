#!/usr/bin/env python3
"""Validation minimale du paquet AI CV Studio - standard library only."""
from pathlib import Path
import csv
import json
import re

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"


def read_jsonl(path):
    records = []
    with path.open("r", encoding="utf-8") as f:
        for line_no, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}:{line_no}: JSON invalide: {exc}") from exc
    return records


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def main():
    counts = {}

    master_path = DATA / "cv_master_private.jsonl"
    anon_path = DATA / "cv_training_anonymized.jsonl"
    train_path = DATA / "cv_generation" / "train.jsonl"
    val_path = DATA / "cv_generation" / "validation.jsonl"
    test_path = DATA / "cv_generation" / "test.jsonl"
    rag_path = DATA / "rag" / "cv_rag_documents.jsonl"
    q_path = DATA / "interview" / "question_bank.jsonl"
    tool_seed_path = DATA / "tools" / "tool_use_seed.jsonl"
    defs_path = DATA / "tools" / "tool_definitions.json"

    required_paths = [anon_path, train_path, val_path, test_path, rag_path, q_path, tool_seed_path, defs_path]
    for p in required_paths:
        require(p.exists(), f"Fichier manquant: {p.relative_to(ROOT)}")

    master = read_jsonl(master_path) if master_path.exists() else None
    anon = read_jsonl(anon_path)
    train = read_jsonl(train_path)
    val = read_jsonl(val_path)
    test = read_jsonl(test_path)
    rag = read_jsonl(rag_path)
    questions = read_jsonl(q_path)
    tool_seed = read_jsonl(tool_seed_path)
    tools = json.loads(defs_path.read_text(encoding="utf-8"))

    counts.update({
        "master_private": len(master) if master is not None else None,
        "training_anonymized": len(anon),
        "sft_train": len(train),
        "sft_validation": len(val),
        "sft_test": len(test),
        "rag_chunks": len(rag),
        "interview_questions": len(questions),
        "tool_seed_scenarios": len(tool_seed),
        "tool_definitions": len(tools),
    })

    # Le corpus peut être étendu (ex. 3795 -> 5000 CV) : on valide la
    # cohérence entre les fichiers plutôt qu'un total codé en dur.
    expected_total = len(anon)
    if master is not None:
        require(len(master) == len(anon), "Le nombre d'enregistrements anonymisés ne correspond pas au master.")
    else:
        print("INFO: data/cv_master_private.jsonl absent (exclusion attendue) - checks master ignorés.")

    # Comptes dynamiques (le dataset peut être re-split/re-nettoyé).
    require(len(train) > 0, "Split train vide.")
    require(len(val) > 0, "Split validation vide.")
    require(len(test) > 0, "Split test vide.")

    # Structure minimale des CV
    for record in anon:
        require("cv_id" in record and "sections" in record, "Enregistrement CV incomplet.")
        sections = record["sections"]
        require("professional_summary" in sections, f"{record.get('cv_id')}: résumé manquant.")
        require("skills" in sections, f"{record.get('cv_id')}: compétences manquantes.")
        require("experience" in sections, f"{record.get('cv_id')}: expérience manquante.")
        require("education" in sections, f"{record.get('cv_id')}: formation manquante.")
        require("identity" not in record, f"{record.get('cv_id')}: champ identity présent dans anonymisé.")

    # Vérifie que les SFT sont structurés en conversations.
    for record in train + val + test:
        msgs = record.get("messages", [])
        require(len(msgs) >= 3, "Exemple SFT sans conversation complète.")
        require(msgs[0].get("role") == "system", "Premier message SFT doit être system.")
        require(msgs[1].get("role") == "user", "Deuxième message SFT doit être user.")
        require(msgs[-1].get("role") == "assistant", "Dernier message SFT doit être assistant.")

    # Contrôle indicatif des contacts dans les jeux de données dérivés.
    email_re = re.compile(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", re.I)
    for label, records in [("anonymized", anon), ("train", train), ("validation", val), ("test", test), ("rag", rag)]:
        text = "\n".join(json.dumps(r, ensure_ascii=False) for r in records)
        require(not email_re.search(text), f"Adresse e-mail détectée dans {label}.")

    # Vérifie les splits à l'aide du fichier de métadonnées.
    meta_path = DATA / "cv_generation" / "metadata.csv"
    require(meta_path.exists(), f"Fichier manquant: {meta_path.relative_to(ROOT)}")
    with meta_path.open("r", encoding="utf-8-sig", newline="") as f:
        metadata = list(csv.DictReader(f))
    cv_splits = {}
    for row in metadata:
        cv_id = row["cv_id"]
        split = row["split"]
        require(cv_id not in cv_splits, f"CV dupliqué dans metadata.csv: {cv_id}")
        cv_splits[cv_id] = split
    require(len(metadata) == expected_total, "Metadata SFT ne couvre pas chaque CV.")

    if master is not None:
        groups = {}
        for record in master:
            cv_id = record["cv_id"]
            identity = record.get("identity", {})
            name = re.sub(r"\s+", " ", (identity.get("full_name") or "").casefold()).strip()
            title = re.sub(r"\s+", " ", (identity.get("professional_title") or "").casefold()).strip()
            key = name + "|" + title
            groups.setdefault(key, set()).add(cv_splits.get(cv_id))
        leaks = [key for key, values in groups.items() if len(values) > 1]
        require(not leaks, f"Fuite de groupes entre splits détectée: {len(leaks)} groupes.")
    else:
        # Sans master, on vérifie au moins la cohérence des IDs avec l'anonymisé.
        anon_ids = {r["cv_id"] for r in anon}
        meta_ids = set(cv_splits.keys())
        require(anon_ids == meta_ids, "Les IDs metadata.csv ne correspondent pas à cv_training_anonymized.jsonl.")

    anon_ids = {r["cv_id"] for r in anon}
    rag_cv_ids = {r.get("source_cv_id") for r in rag}
    require(rag_cv_ids == anon_ids, "Les chunks RAG ne couvrent pas exactement les CV anonymisés.")

    print("Validation OK")
    for key, value in counts.items():
        print(f"- {key}: {value}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ERREUR: {exc}", file=sys.stderr)
        sys.exit(1)
