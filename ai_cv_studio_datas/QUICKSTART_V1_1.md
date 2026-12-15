# AI CV Studio — démarrage de l'extension v1.1

1. Décompresser l'archive d'entraînement.
2. Ouvrir `ai_cv_studio_dataset_v1/README.md`.
3. Vérifier la structure :
   ```bash
   python tools/validate_v1_1.py
   ```
4. Pour un premier SFT, choisir **une seule tâche** :
   - entretien : `data/interview/sft_train.jsonl`
   - découverte : `data/experience_discovery/sft_train.jsonl`
   - preuve des qualités : `data/experience_discovery/quality_evidence_sft_train.jsonl`
   - reformulation CV : `data/cv_boosting/sft_train.jsonl`
   - tool calling : `data/tool_agent/sft_train.jsonl`
5. Utiliser le fichier `sft_validation.jsonl` correspondant pour l'évaluation pendant l'entraînement.
6. Ne jamais charger `sft_test.jsonl` dans l'entraînement ou le réglage d'hyperparamètres.
7. Garder `data/evaluation/test_cases.jsonl` hors entraînement.

Les fichiers SFT sont des JSONL où chaque ligne contient une clé `messages`. Avant un entraînement TRL, vérifier que le tokenizer du modèle applique le chat template attendu et que le format des tool calls est accepté par ce modèle.

Les fichiers de l'extension sont des graines de démarrage contrôlées par règles. Ils ne remplacent ni des données de production, ni les tests utilisateurs, ni une revue RH.
