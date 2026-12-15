#!/usr/bin/env python3
"""Validate the AI CV Studio tool-agent v3 dataset."""
import json
from pathlib import Path
from collections import Counter
from jsonschema import validate

ROOT = Path(__file__).resolve().parent
CATALOG = json.loads((ROOT / "tool_definitions_v3.json").read_text(encoding="utf-8"))
TOOLS = {item["name"]: item for item in CATALOG}
assert "search_cv_reference" not in TOOLS, "PDF RAG search is intentionally excluded"

def read_jsonl(path):
    rows = []
    with path.open(encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, 1):
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    raise ValueError(f"{path.name}:{line_no}: {exc}") from exc
    return rows

def check_messages(example_id, messages):
    calls = {}
    for message in messages:
        if message.get("role") == "assistant":
            for call in message.get("tool_calls", []):
                fn = call["function"]
                name = fn["name"]
                if name not in TOOLS:
                    raise AssertionError(f"{example_id}: unknown tool {name}")
                args = json.loads(fn["arguments"])
                validate(args, TOOLS[name]["parameters"])
                calls[call["id"]] = name
        elif message.get("role") == "tool":
            call_id = message.get("tool_call_id")
            if call_id not in calls:
                raise AssertionError(f"{example_id}: orphan tool result {call_id}")
            if message.get("name") != calls[call_id]:
                raise AssertionError(f"{example_id}: tool result name mismatch")
    return len(calls)

ids = set()
counter = Counter()
split_counts = {}
for split in ("train", "validation", "test"):
    rows = read_jsonl(ROOT / f"all_examples_{split}.jsonl")
    split_counts[split] = len(rows)
    for row in rows:
        if row["example_id"] in ids:
            raise AssertionError(f"Duplicate example id: {row['example_id']}")
        ids.add(row["example_id"])
        n_calls = check_messages(row["example_id"], row["messages"])
        if row["task"] == "tool_use":
            counter[row["tool_name"]] += 1
        elif row["task"] == "tool_safety_no_call" and n_calls != 0:
            raise AssertionError(f"{row['example_id']}: no-call example contains a tool call")

for name in TOOLS:
    if counter[name] < 18:
        raise AssertionError(f"{name}: expected at least 18 positive examples, got {counter[name]}")

print("Validation passed")
print(f"Tools: {len(TOOLS)}")
print(f"Positive tool-call examples: {sum(counter.values())}")
print(f"SFT records: {split_counts}")
