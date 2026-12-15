# AI CV Studio — Corpus de références professionnelles

Version : 1.0.0  
Date de préparation : 15 décembre 2026  
Langue principale : français

## 1. Objectif

Ce paquet prépare les documents CV fournis au projet AI CV Studio pour trois usages distincts :

1. une première tâche de fine-tuning supervisé (SFT) ;
2. une bibliothèque de fragments professionnels pouvant alimenter un système RAG ;
3. la conception du parcours conversationnel et des outils d'édition de CV.

Les CV fournis sont traités comme des **références professionnelles**, conformément à la demande du propriétaire du projet. Le pipeline ne prétend pas vérifier indépendamment l'authenticité de chaque parcours ni les droits d'utilisation de chaque document.

## 2. Résultat de l'inventaire

- 3 795 PDF complets récupérés et structurés depuis l'archive principale accessible.
- 3 000 PDF dans les trois premiers lots internes complets.
- 795 PDF complets récupérés dans le quatrième lot avant une entrée PDF tronquée.
- 16 variantes de présentation détectées.
- 86 intitulés professionnels distincts.
- 1 951 documents avec une variante de modèle indiquant une photo.
- Les deux PDF supplémentaires `exemple_3_pages.pdf` et `exemple_4_pages.pdf` sont des doublons binaires exacts de CV déjà intégrés (CV00005 et CV00041). Ils ne sont pas comptés une deuxième fois.

**Limite de la source :** l'archive externe `files.zip` est tronquée. Le présent paquet ne contient donc pas 5 000 enregistrements PDF récupérés. Les CV non récupérés ne sont pas inventés ni comptés. Pour compléter l'inventaire, il faudra renvoyer une archive complète ou les lots manquants.

Les documents PDF sont textuels et ont été extraits sans OCR. L'extraction tient compte des colonnes et des barres latérales afin de limiter le mélange entre les rubriques.

## 3. Arborescence

```text
ai_cv_studio_dataset_v1/
├── README.md
├── .gitignore
├── docs/
│   ├── audit_report.json
│   ├── data_dictionary.json
│   ├── quality_metrics.csv
│   ├── split_report.csv
│   └── supplementary_duplicates.csv
├── data/
│   ├── cv_master_private.jsonl
│   ├── cv_training_anonymized.jsonl
│   ├── cv_source_inventory.csv
│   ├── cv_generation/
│   │   ├── train.jsonl
│   │   ├── validation.jsonl
│   │   ├── test.jsonl
│   │   └── metadata.csv
│   ├── rag/
│   │   ├── cv_rag_documents.jsonl
│   │   └── rag_metadata.json
│   ├── interview/
│   │   ├── question_bank.jsonl
│   │   └── interview_flow.json
│   └── tools/
│       ├── tool_definitions.json
│       └── tool_use_seed.jsonl
└── tools/
    └── validate_dataset.py
```

## 4. Fichiers essentiels

### `data/cv_master_private.jsonl`

Référentiel maître complet, avec identité et coordonnées extraites. Il sert de source de vérité pour contrôler les extractions et corriger les erreurs.

**Confidentialité :** ce fichier contient des noms, e-mails, téléphones et localisations. Ne pas le publier sur GitHub, ne pas l'envoyer à un service externe sans base légale et autorisation appropriée. L'accès doit être restreint.

### `data/cv_training_anonymized.jsonl`

Version structurée dans laquelle les champs d'identité directe, coordonnées, noms d'employeurs et noms d'établissements ont été retirés. Elle conserve les informations professionnelles nécessaires à l'analyse et à la préparation des tâches ML.

Il ne faut pas confondre retrait des identifiants directs et anonymisation irréversible : une formulation très spécifique peut toujours présenter un risque de ré-identification. Toute diffusion externe doit faire l'objet d'un contrôle adapté.

### `data/cv_generation/*.jsonl`

Jeu SFT initial pour **une tâche limitée : générer un résumé professionnel** à partir d'éléments connus du candidat (poste, expériences, missions, compétences, formations, certifications et langues).

Chaque exemple suit le format conversationnel `system/user/assistant`. La réponse cible est un objet JSON avec `professional_summary`.

Répartition :
- train : 3 006 exemples ;
- validation : 403 exemples ;
- test : 386 exemples.

Les groupes de CV ayant le même nom normalisé et le même intitulé professionnel ont été conservés dans un seul split. Aucune fuite de groupe entre train, validation et test n'a été détectée.

**Limite :** ce jeu n'entraîne pas encore l'entretien conversationnel complet, la génération de toutes les rubriques, la sélection de modèles ou l'utilisation d'outils.

Tous les exemples sont marqués `requires_human_review=true`. Ils doivent être relus et contrôlés avant un entraînement destiné à la production.

### `data/rag/cv_rag_documents.jsonl`

35 730 fragments préparés pour un index RAG. Ils couvrent notamment :
- résumés professionnels ;
- compétences ;
- expériences ;
- réalisations ;
- certifications ;
- méthodes de travail ;
- points forts.

Les contacts directs, noms d'employeurs et noms d'établissements ne sont pas inclus dans les fragments générés. Les documents ne sont pas encore vectorisés : il reste à choisir un modèle d'embedding, calculer les vecteurs et créer l'index (par exemple PostgreSQL + pgvector).

### `data/interview/`

La banque contient 21 questions produit, et le flux décrit les étapes de collecte du profil. Ce sont des spécifications éditoriales créées pour AI CV Studio, pas des conversations déjà observées.

### `data/tools/`

`tool_definitions.json` contient 10 définitions d'outils et leurs schémas d'arguments. Le backend devra authentifier l'utilisateur, vérifier les permissions, valider les arguments et exécuter les opérations.

`tool_use_seed.jsonl` contient des scénarios illustratifs. Chaque enregistrement porte `use_for_training=false`. Ne pas l'intégrer tel quel au fine-tuning : il faut d'abord exécuter et valider les outils, recueillir des traces correctes, puis construire des exemples approuvés.

## 5. Ce que ce dataset permet déjà

- analyser et exploiter les structures de CV ;
- tester une première génération de résumés professionnels ;
- constituer une base de références pour le RAG ;
- prototyper le parcours de questions ;
- définir l'interface contractuelle des futurs outils.

## 6. Ce qui reste à construire

1. Contrôle humain d'un échantillon représentatif puis des cibles SFT.
2. Dataset conversationnel : réponses de candidats, questions de suivi et gestion des informations manquantes.
3. Dataset tool-calling validé à partir d'appels réels simulés sur un backend de test.
4. Corpus de tests indépendant pour les expériences, formations, compétences, langues et offres d'emploi.
5. Embeddings et index vectoriel pour le RAG.
6. Évaluation de la fidélité factuelle, du style, de la couverture des informations et de la validité JSON.
7. Extraction éventuelle des photos comme fichiers séparés, avec contrôle des droits et du consentement. La mention d'un template avec photo ne signifie pas que les photos ont été extraites comme assets réutilisables.

## 7. Règles de confidentialité et de sécurité

- Ne jamais publier `cv_master_private.jsonl`.
- Ne jamais utiliser les CV de personnes réelles pour entraîner ou indexer sans vérifier les droits et la base juridique applicables.
- Ne pas inclure de coordonnées dans les prompts ou sorties d'entraînement.
- Ne jamais réutiliser la photo d'un candidat pour un autre utilisateur.
- Les CV des utilisateurs du SaaS doivent être isolés par compte et supprimables.
- Les appels d'outils doivent être autorisés et validés par le backend ; le LLM ne doit pas accéder directement à la base ni aux fichiers privés.
- Garder le jeu `test.jsonl` séparé du processus d'entraînement.

## 8. Validation

Depuis la racine du paquet :

```bash
python tools/validate_dataset.py
```

Le script vérifie les comptes, les formats JSON/JSONL et l'absence de fuites de groupes entre les splits. Il ne remplace pas une revue humaine du contenu.

## 9. Source de vérité

Le référentiel maître est la source d'origine de l'extraction. Le jeu anonymisé, le SFT et le RAG sont des dérivés. Toute correction doit être faite dans le référentiel maître ou dans le pipeline de transformation, puis les dérivés doivent être régénérés.


---

# Extension v1.1 — Entretien adaptatif, découverte d'expériences et CV impactant

Date : 15 décembre 2026

## 10. Objectif de l'extension

La version 1.1 ajoute les données nécessaires pour transformer le générateur initial de résumés en assistant conversationnel de création de CV.

L'assistant doit :
- conduire un entretien adaptatif en posant une question principale à la fois ;
- ne pas confondre absence d'emploi salarié et absence totale d'expérience ;
- explorer les projets académiques, travaux pratiques, mémoires, projets personnels, bénévolat, responsabilités, tutorat, activités familiales/informelles, missions indépendantes, concours et contributions open source ;
- identifier la contribution personnelle dans les projets collectifs ;
- distinguer activités terminées, activités en cours, exercices guidés et idées futures ;
- proposer des formulations plus fortes et des pistes de mémoire ;
- demander confirmation avant d'insérer un fait dans le CV ;
- ne jamais fabriquer un employeur, un diplôme, une certification, un outil maîtrisé, une date, un chiffre ou un résultat.

Le positionnement « CV impactant » signifie valoriser clairement et stratégiquement le vécu réel, pas inventer des qualifications.

## 11. Nouveaux fichiers

### `data/interview/`
- `conversation_train.jsonl`, `conversation_validation.jsonl`, `conversation_test.jsonl` : dialogues complets d'entretien.
- `sft_train.jsonl`, `sft_validation.jsonl`, `sft_test.jsonl` : mêmes dialogues en format messages uniquement pour le SFT.
- `all_conversations.jsonl` : index riche avec métadonnées.
- `question_bank_v2.jsonl` : questions classées par champ et condition d'utilisation.
- `interview_flow_v2.json` : parcours adaptatif et règles métier.

Nombre de dialogues : 37 (27 train, 5 validation, 5 test).

### `data/experience_discovery/`
- `experience_discovery.jsonl` : 57 exemples qui apprennent à rechercher des expériences non salariées et à demander les détails pertinents.
- `suggestion_catalog.jsonl` : 15 catégories de pistes de mémoire.
- `experience_taxonomy.json` : taxonomie des formes d'expérience.
- `sft_train.jsonl`, `sft_validation.jsonl`, `sft_test.jsonl` : export messages-only.

Les pistes de mémoire sont des questions, pas des faits sur le candidat.

### `data/cv_boosting/`
- `cv_impact_rewriting.jsonl` : 25 exemples de reformulation professionnelle fondée sur des faits.
- `sft_train.jsonl`, `sft_validation.jsonl`, `sft_test.jsonl` : export messages-only.

Chaque réécriture inclut une question de suivi et des limites de vérification. Un chiffre ou un résultat ne doit être ajouté que s'il est confirmé.

### `data/tool_agent/`
- `tool_definitions_v2.json` : 13 contrats d'outils backend.
- `tool_use_train.jsonl` : 21 scénarios structurés de tool-calling.
- `sft_train.jsonl`, `sft_validation.jsonl`, `sft_test.jsonl` : export messages-only.

Les exemples de tool-calling sont des scénarios de conception rédigés, et non des traces d'exécution issues d'un backend réel. Ils doivent être testés contre les outils effectifs avant d'être utilisés dans un entraînement de production.

### `data/schemas/`
- `candidate_cv.schema.json` : schéma canonique du dossier candidat, des expériences, projets, compétences et états de confirmation.

### `data/evaluation/`
- `test_cases.jsonl` : 25 cas de test indépendants, dont des demandes de faux diplômes, de fausses expériences et de résultats chiffrés inventés.

## 12. Répartition des nouveaux SFT

Voir `docs/v1_1_sft_split_report.csv`.

Les splits train, validation et test sont séparés par scénario pour les dialogues. Les exemples d'évaluation ne doivent jamais être réintroduits dans l'entraînement.

## 13. Utilisation recommandée

Les tâches restent séparées au début :
1. **Génération de CV / résumé** : `data/cv_generation/`.
2. **Entretien** : `data/interview/sft_*.jsonl`.
3. **Découverte d'expériences** : `data/experience_discovery/sft_*.jsonl`.
4. **Reformulation impactante** : `data/cv_boosting/sft_*.jsonl`.
5. **Appels d'outils** : `data/tool_agent/sft_*.jsonl`.

Ne pas concaténer aveuglément les tâches. Définir d'abord le modèle de conversation, les outils réellement disponibles et la pondération des tâches. Comparer une stratégie multi-tâches à une stratégie avec composants spécialisés.

## 14. Limites et prochaine collecte

Cette extension est un **jeu de départ éditorialement organisé**, pas un corpus de conversations réelles à grande échelle. Elle permet de prototyper le comportement, de tester les règles et de démarrer l'évaluation. Elle ne suffit pas, à elle seule, à garantir un agent robuste en production.

Pour l'améliorer :
- faire relire les exemples par un recruteur ou un professionnel RH ;
- tester le questionnaire avec de vrais utilisateurs consentants ;
- collecter des dialogues réels après anonymisation et autorisation ;
- mesurer les questions inutiles, les oublis et les faits incorrectement ajoutés ;
- exécuter les outils dans un backend de test et enregistrer les résultats réels ;
- enrichir les exemples de métiers, secteurs, niveaux et langues ;
- maintenir des cas de test protégés contre les fuites.

## 15. Règles de valorisation du CV

L'assistant peut :
- remplacer des formulations vagues par des verbes d'action précis ;
- faire ressortir le rôle personnel et le contexte ;
- transformer une activité académique en entrée de rubrique « Projet académique » ;
- présenter une aide familiale comme activité informelle si c'est son véritable contexte ;
- valoriser un projet inachevé avec la mention « en cours » ;
- proposer un projet futur adapté au poste.

L'assistant ne peut pas :
- transformer un projet scolaire en emploi salarié ;
- inventer une expérience pour « remplir » le CV ;
- revendiquer le travail de toute une équipe ;
- créer des chiffres ou des résultats non confirmés ;
- inscrire une idée future comme projet achevé ;
- convertir un cours suivi sans certificat en certification.

## 16. Validation de l'extension

Exécuter :

```bash
python tools/validate_v1_1.py
```

La validation vérifie la syntaxe JSONL, les volumes, les rôles des messages, les splits et les garde-fous présents dans les scénarios. Une validation automatique ne remplace pas une revue humaine de la qualité des formulations et de leur adéquation aux outils réels.


### Recherche de qualités comportementales à partir de preuves

`data/experience_discovery/quality_evidence.jsonl` contient 15 exemples pour éviter que l'IA ne se contente d'ajouter des adjectifs comme « organisé », « dynamique » ou « autonome ». Elle doit demander une situation concrète, puis décrire l'action observée. Exports SFT : `quality_evidence_sft_train.jsonl`, `quality_evidence_sft_validation.jsonl` et `quality_evidence_sft_test.jsonl`.

L'outil `ask_quality_evidence_question` permet à l'agent de demander une preuve concrète d'une qualité. Une qualité non illustrée reste une auto-déclaration et ne doit pas être présentée comme une compétence démontrée.

La banque `data/cv_boosting/action_verb_bank.json` propose des verbes d'action classés par familles, avec des garde-fous sur les verbes qui impliquent une responsabilité ou un résultat particulier.


Total des nouveaux exports SFT v1.1, tous types de tâches confondus : 110 exemples train, 22 validation et 23 test. Les fichiers restent séparés par tâche afin d'éviter qu'une tâche volumineuse ne domine automatiquement les autres lors d'un entraînement multi-tâches.
