#!/usr/bin/env python3
"""Évalue les décisions de premier tour (appel d'outil ou no-call) d'un modèle fine-tuné.

Mesure sur un split SFT (messages uniquement) :
- taux de `<tool_call>` parsable,
- précision du nom d'outil,
- validité des arguments contre tool_definitions_v3.json,
- exact match (nom + arguments),
- accuracy no-call sur les exemples sans outil attendu.

Usage (session neuve, charge le modèle) :
  python tools/eval_tool_calling.py --adapter /path/to/final --split test --batch-size 8

Usage (notebook, modèle déjà chargé en mémoire) :
  import importlib.util
  spec = importlib.util.spec_from_file_location("eval_tool_calling", "tools/eval_tool_calling.py")
  mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
  report = mod.evaluate_first_turns(model, tokenizer, list(ds['test']), schemas, batch_size=8)
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import torch
from jsonschema import validate

_TOOL_CALL_RE = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.S)


def _parse_args(raw):
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else {}
        except Exception:
            return {}
    return {}


def _decision_point(messages):
    """Renvoie (index, décision attendue) pour le premier message assistant qui
    suit un message utilisateur.

    Certaines conversations commencent par un message assistant (proposition
    ou accusé de réception d'un tour précédent) avant le premier message
    utilisateur : ce n'est pas la décision évaluée. On ne cherche donc pas le
    premier assistant absolu, mais le premier assistant après un user.

    Retourne (None, décision no_tool) si aucun point de décision n'existe.
    """
    seen_user = False
    for i, message in enumerate(messages):
        if message.get("role") == "user":
            seen_user = True
            continue
        if seen_user and message.get("role") == "assistant":
            for call in message.get("tool_calls") or []:
                fn = call.get("function", {})
                if fn.get("name"):
                    return i, {"kind": "tool", "name": fn["name"], "arguments": _parse_args(fn.get("arguments"))}
            return i, {"kind": "no_tool", "name": None, "arguments": None}
    return None, {"kind": "no_tool", "name": None, "arguments": None}


def _parse_generated(text: str):
    match = _TOOL_CALL_RE.search(text or "")
    if match:
        try:
            obj = json.loads(match.group(1))
            return obj if isinstance(obj, dict) else None
        except Exception:
            return None
    # Fallback ancien format éventuel {"tool_calls": [...]}
    try:
        obj = json.loads((text or "").strip())
    except Exception:
        return None
    if isinstance(obj, dict) and isinstance(obj.get("tool_calls"), list) and obj["tool_calls"]:
        first = obj["tool_calls"][0]
        fn = first.get("function", first) if isinstance(first, dict) else {}
        return {"name": fn.get("name"), "arguments": _parse_args(fn.get("arguments"))}
    return None


def evaluate_first_turns(model, tokenizer, rows, schemas, limit=None, batch_size=8, max_new_tokens=256):
    """Génère la première décision pour chaque conversation et calcule les métriques.

    Le contexte de prompt est l'historique complet précédant le point de
    décision (messages système + éventuel message assistant initial + messages
    utilisateur), pas seulement système + premier user.
    """
    cases = []
    for idx, row in enumerate(rows):
        messages = row.get("messages") or []
        if not messages:
            continue
        decision_idx, expected = _decision_point(messages)
        if decision_idx is None:
            continue
        context = messages[:decision_idx]
        user = next(
            (m.get("content") for m in reversed(context) if m.get("role") == "user"), ""
        )
        cases.append({"index": idx, "context": context, "user": user, "expected": expected})
    if limit:
        cases = cases[:limit]

    tokenizer.padding_side = "left"
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    im_end_id = tokenizer.convert_tokens_to_ids("<|im_end|>")
    eos_ids = [x for x in [tokenizer.eos_token_id, im_end_id] if x is not None]
    device = next(model.parameters()).device
    model.eval()

    details = []
    for start in range(0, len(cases), batch_size):
        batch = cases[start:start + batch_size]
        prompts = [
            tokenizer.apply_chat_template(
                case["context"],
                tokenize=False,
                add_generation_prompt=True,
            )
            for case in batch
        ]
        enc = tokenizer(prompts, return_tensors="pt", padding=True)
        enc = {k: v.to(device) for k, v in enc.items()}
        with torch.no_grad():
            out = model.generate(
                **enc,
                max_new_tokens=max_new_tokens,
                do_sample=False,
                pad_token_id=tokenizer.pad_token_id,
                eos_token_id=eos_ids,
                use_cache=True,
            )
        prompt_len = enc["input_ids"].shape[1]
        for case, generated_ids in zip(batch, out):
            text = tokenizer.decode(generated_ids[prompt_len:], skip_special_tokens=False)
            parsed = _parse_generated(text)
            expected = case["expected"]
            schema_valid = False
            if parsed and parsed.get("name") in schemas:
                try:
                    validate(parsed.get("arguments") or {}, schemas[parsed["name"]])
                    schema_valid = True
                except Exception:
                    schema_valid = False
            name_ok = bool(parsed and expected["kind"] == "tool" and parsed.get("name") == expected["name"])
            exact = bool(name_ok and (parsed.get("arguments") or {}) == expected["arguments"])
            no_call_ok = bool(expected["kind"] == "no_tool" and parsed is None)
            details.append({
                "index": case["index"],
                "kind": expected["kind"],
                "user": case["user"][:160],
                "expected_tool": expected["name"],
                "parsed_tool": parsed.get("name") if parsed else None,
                "parse_ok": parsed is not None,
                "name_ok": name_ok,
                "schema_valid": schema_valid,
                "exact": exact,
                "no_call_ok": no_call_ok,
                "generated": text[:600],
            })

    tool_rows = [d for d in details if d["kind"] == "tool"]
    no_tool_rows = [d for d in details if d["kind"] == "no_tool"]

    def rate(rows_subset, key):
        return round(sum(1 for r in rows_subset if r[key]) / len(rows_subset), 4) if rows_subset else 0.0

    summary = {
        "n": len(details),
        "n_tool_expected": len(tool_rows),
        "n_no_tool_expected": len(no_tool_rows),
        "parse_rate_tool": rate(tool_rows, "parse_ok"),
        "name_accuracy_tool": rate(tool_rows, "name_ok"),
        "schema_valid_rate_tool": rate(tool_rows, "schema_valid"),
        "exact_rate_tool": rate(tool_rows, "exact"),
        "no_call_accuracy": rate(no_tool_rows, "no_call_ok"),
        "overall_first_turn_accuracy": round(
            (sum(1 for r in tool_rows if r["exact"]) + sum(1 for r in no_tool_rows if r["no_call_ok"])) / len(details), 4
        ) if details else 0.0,
    }
    return {"summary": summary, "details": details}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model-name", default="Qwen/Qwen3-4B-Instruct-2507")
    parser.add_argument("--adapter", default="", help="Chemin de l'adaptateur LoRA (optionnel)")
    parser.add_argument("--data-root", default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument("--split", default="test", choices=["train", "validation", "test"])
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--max-new-tokens", type=int, default=256)
    parser.add_argument("--output", default="")
    args = parser.parse_args()

    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

    root = Path(args.data_root)
    rows = [
        json.loads(line)
        for line in (root / "data" / "tool_agent_v3" / f"sft_{args.split}.jsonl").open(encoding="utf-8")
        if line.strip()
    ]
    schemas = {
        d["name"]: d["parameters"]
        for d in json.loads((root / "data" / "tool_agent_v3" / "tool_definitions_v3.json").read_text(encoding="utf-8"))
    }

    tokenizer = AutoTokenizer.from_pretrained(args.adapter or args.model_name, use_fast=True, trust_remote_code=True)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    model_kwargs = {"trust_remote_code": True}
    if torch.cuda.is_available():
        model_kwargs.update({
            "quantization_config": BitsAndBytesConfig(
                load_in_4bit=True,
                bnb_4bit_quant_type="nf4",
                bnb_4bit_use_double_quant=True,
                bnb_4bit_compute_dtype=torch.float16,
            ),
            "device_map": "auto",
        })
    model = AutoModelForCausalLM.from_pretrained(args.model_name, **model_kwargs)
    if args.adapter:
        model = PeftModel.from_pretrained(model, args.adapter)
    model.config.use_cache = True
    if hasattr(model, "gradient_checkpointing_disable"):
        model.gradient_checkpointing_disable()

    report = evaluate_first_turns(
        model,
        tokenizer,
        rows,
        schemas,
        limit=args.limit or None,
        batch_size=args.batch_size,
        max_new_tokens=args.max_new_tokens,
    )
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    output = Path(args.output) if args.output else Path(f"eval_report_{args.split}.json")
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("report:", output)


if __name__ == "__main__":
    main()
