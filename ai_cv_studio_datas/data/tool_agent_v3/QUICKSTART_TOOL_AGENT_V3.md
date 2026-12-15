# Quickstart — AI CV Studio Tool Agent v1.2

1. Charger `data/tool_agent_v3/tool_definitions_v3.json`.
2. Connecter chaque nom d'outil à une fonction backend réelle.
3. Utiliser `openai_tools_v3.json` si le framework attend la structure `{type:function,function:{...}}`.
4. Tester d'abord les fonctions sans effets de bord : `get_candidate_profile`, `ask_experience_discovery_question`, `ask_quality_evidence_question`, `analyze_job_offer`, `preview_cv`.
5. Implémenter ensuite les écritures, photos, changements de modèle et exports avec les confirmations précisées dans `BACKEND_TOOL_CONTRACTS.md`.
6. Pour l'entraînement, utiliser `sft_train.jsonl` et `sft_validation.jsonl`, puis réserver le test pour l'évaluation finale.
7. Adapter le format des appels d'outils au chat template du modèle choisi (Qwen3, Llama, etc.).

Ne pas publier le référentiel privé de CV ni les informations de contact. Le RAG doit fournir des exemples de style autorisés et anonymisés, pas des identités ou coordonnées d'autres candidats.
