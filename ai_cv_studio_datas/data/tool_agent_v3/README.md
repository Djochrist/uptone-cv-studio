# Tool Agent v3 — AI CV Studio

Catalogue canonique de la version 1.2.0. Il contient 23 outils hors recherche RAG dans les PDF.

Fichiers principaux :
- `tool_definitions_v3.json`: définitions fonctionnelles et JSON Schema.
- `openai_tools_v3.json`: format standard de déclaration des fonctions.
- `tool_call_examples_all.jsonl`: 414 exemples de tool-calling.
- `safety_no_call_examples.jsonl`: 24 situations où aucun appel ne doit être effectué.
- `multi_step_workflows.jsonl`: 10 scénarios multi-étapes.
- `sft_train.jsonl`, `sft_validation.jsonl`, `sft_test.jsonl`: données conversationnelles.
- `BACKEND_TOOL_CONTRACTS.md`: exigences d'implémentation et de sécurité.
- `validate_tool_agent_v3.py`: validation locale.

Les exemples sont des scénarios synthétiques. Les résultats d'outils sont illustratifs, non issus d'un backend actif.
