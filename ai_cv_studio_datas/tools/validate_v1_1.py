#!/usr/bin/env python3
"""Validation de l'extension AI CV Studio v1.1 — standard library only."""
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"

def load_jsonl(path):
    rows=[]
    with path.open("r",encoding="utf-8") as f:
        for n,line in enumerate(f,1):
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except Exception as exc:
                    raise ValueError(f"{path.relative_to(ROOT)} ligne {n}: {exc}")
    return rows

def check(condition,message):
    if not condition:
        raise AssertionError(message)

def main():
    expected = {
      "data/interview/all_conversations.jsonl":37,
      "data/experience_discovery/experience_discovery.jsonl":57,
      "data/experience_discovery/suggestion_catalog.jsonl":15,
      "data/cv_boosting/cv_impact_rewriting.jsonl":25,
      "data/tool_agent/tool_use_train.jsonl":21,
      "data/evaluation/test_cases.jsonl":25,
      "data/experience_discovery/quality_evidence.jsonl":15
    }
    counts={}
    for rel,n in expected.items():
        rows=load_jsonl(ROOT/rel)
        counts[rel]=len(rows)
        check(len(rows)==n,f"{rel}: attendu {n}, obtenu {len(rows)}")

    # SFT messages: valid role order and at least one assistant target.
    sft_files=[]
    for task in ["interview","experience_discovery","cv_boosting","tool_agent"]:
        for split in ["train","validation","test"]:
            p=DATA/task/f"sft_{split}.jsonl"
            rows=load_jsonl(p)
            sft_files.append((task,split,rows))
            for i,row in enumerate(rows,1):
                msgs=row.get("messages",[])
                check(len(msgs)>=3,f"{p.relative_to(ROOT)}:{i}: conversation trop courte")
                check(msgs[0].get("role")=="system",f"{p.relative_to(ROOT)}:{i}: system manquant")
                check(msgs[-1].get("role")=="assistant",f"{p.relative_to(ROOT)}:{i}: cible assistant manquante")
                check(any(m.get("role")=="user" for m in msgs),f"{p.relative_to(ROOT)}:{i}: user manquant")

    # Quality evidence SFT exports.
    for split in ["train","validation","test"]:
        p=DATA/"experience_discovery"/f"quality_evidence_sft_{split}.jsonl"
        rows=load_jsonl(p)
        expected_quality={"train":10,"validation":2,"test":3}[split]
        check(len(rows)==expected_quality,f"{p.relative_to(ROOT)}: nombre inattendu")
        for i,row in enumerate(rows,1):
            msgs=row.get("messages",[])
            check(len(msgs)==5 and msgs[-1].get("role")=="assistant",
                  f"{p.relative_to(ROOT)}:{i}: exemple qualité invalide")

    # No same interview scenario appears in multiple splits.
    split_ids={}
    for split in ["train","validation","test"]:
        for r in load_jsonl(DATA/"interview"/f"conversation_{split}.jsonl"):
            sid=r["scenario_id"]
            check(sid not in split_ids,f"Scénario dupliqué entre splits: {sid}")
            split_ids[sid]=split

    # All add-experience tool calls require candidate confirmation.
    tool_rows=load_jsonl(DATA/"tool_agent"/"tool_use_train.jsonl")
    for r in tool_rows:
        for m in r["messages"]:
            for tc in m.get("tool_calls",[]):
                fn=tc.get("function",{})
                args=fn.get("arguments","{}")
                if isinstance(args,str):
                    args=json.loads(args)
                if fn.get("name") in ("add_cv_experience","add_cv_project"):
                    check(args.get("candidate_confirmed") is True,
                          f"{r['example_id']}: ajout sans confirmation")
                if fn.get("name")=="export_cv_pdf":
                    check(args.get("confirmed_by_user") is True,
                          f"{r['example_id']}: export sans confirmation")

    # Check that the tool definitions are valid JSON and names are unique.
    defs=json.loads((DATA/"tool_agent"/"tool_definitions_v2.json").read_text(encoding="utf-8"))
    names=[d["name"] for d in defs]
    check(len(names)==13,"Le registre doit contenir 13 outils.")
    check(len(names)==len(set(names)),"Noms d'outils dupliqués.")

    # Every tool call in the curated examples must have a declared tool.
    declared=set(names)
    for r in tool_rows:
        for m in r["messages"]:
            for tc in m.get("tool_calls",[]):
                fn=tc.get("function",{})
                check(fn.get("name") in declared,f"{r['example_id']}: outil non déclaré {fn.get('name')}")

    # Ensure evaluation cases are explicitly held out.
    evals=load_jsonl(DATA/"evaluation"/"test_cases.jsonl")
    check(all(x.get("split")=="test_only" for x in evals),"Cas d'évaluation à garder hors entraînement.")

    print("VALIDATION V1.1 OK")
    for k,v in expected.items():
        print(f"- {k}: {v}")
    print("- tool_definitions:",len(defs))
    print("- SFT files:",len(sft_files))
    print("- interview split IDs:",len(split_ids))
    print("- evaluation cases: held out")
    print("Note: validation structurelle seulement; revue humaine du contenu et tests backend toujours requis.")
    return 0

if __name__=="__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("VALIDATION FAILED:",e,file=sys.stderr)
        sys.exit(1)
