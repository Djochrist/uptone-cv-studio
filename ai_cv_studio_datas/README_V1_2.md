# AI CV Studio Dataset v1.2

Cette version ajoute un corpus d'utilisation des outils de l'agent. La base PDF/RAG existante est conservée; l'outil de recherche dans les CV (`search_cv_reference`) est volontairement exclu de la nouvelle liste, puisque la base PDF existante remplit déjà ce rôle.

## Nouveau contenu : `data/tool_agent_v3/`

- `tool_definitions_v3.json` : 23 contrats d'outils (JSON Schema).
- `openai_tools_v3.json` : même catalogue au format tools de type OpenAI.
- `tool_registry_policy.json` : classe de risque et règles de confirmation.
- `tool_call_examples_all.jsonl` : 414 exemples positifs de tool-calling.
- `safety_no_call_examples.jsonl` : 24 situations où l'agent doit clarifier, attendre ou refuser l'appel d'un outil.
- `multi_step_workflows.jsonl` : 10 workflows multi-étapes.
- `sft_train.jsonl`, `sft_validation.jsonl`, `sft_test.jsonl` : corpus conversationnels pour SFT, avec le champ `messages`.
- `all_examples_*.jsonl` : mêmes splits avec métadonnées de provenance et d'évaluation.
- `tool_coverage.csv` : couverture par outil.
- `BACKEND_TOOL_CONTRACTS.md` : règles métier et sécurité.

## Volumes

- 23 outils.
- 414 exemples positifs, soit 18 par outil (12 train, 3 validation, 3 test).
- 24 exemples de sécurité sans appel d'outil (18 train, 3 validation, 3 test).
- 10 workflows multi-étapes (7 train, 1 validation, 2 test).
- SFT total : 301 train, 73 validation, 74 test.

## Important

Le corpus v1.2 est un dataset d'entraînement et une spécification d'interface, pas une application backend déjà déployée. Les fonctions doivent encore être programmées et sécurisées. Les exemples sont synthétiques et doivent être évalués par des humains avant entraînement de production.

Les outils ne font pas eux-mêmes la recherche dans le corpus PDF. La base RAG existante reste séparée.
