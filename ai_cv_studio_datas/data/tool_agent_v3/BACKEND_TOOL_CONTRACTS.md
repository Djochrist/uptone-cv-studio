# AI CV Studio — Contrat des outils v3

## Périmètre

Cette version décrit les outils de l'agent CV, à l'exception volontaire de `search_cv_reference` / recherche dans la bibliothèque de CV. Le corpus PDF existant est conservé comme base documentaire séparée.

Les 23 outils définis ici sont des **contrats d'interface et des exemples de tool-calling**. Ils ne constituent pas encore un backend opérationnel. Chaque fonction doit être implémentée, reliée à l'authentification, testée et limitée au CV de l'utilisateur connecté.

## Principe de fonctionnement

1. Le modèle choisit un outil et formule des arguments structurés.
2. Le backend authentifie l'utilisateur et détermine le brouillon courant depuis sa session.
3. Le backend valide les arguments contre le schéma et les règles métier.
4. Il exécute uniquement l'action autorisée.
5. Il retourne un résultat au modèle.
6. Le modèle explique à l'utilisateur le résultat réellement retourné.

Le modèle ne doit jamais inventer `candidate_id`, `cv_id`, `asset_id`, `experience_ref`, `preview_ref` ou autres identifiants backend. Les références opaques sont émises par le backend et réutilisées seulement lorsqu'elles sont présentes dans l'historique de conversation.

## États à conserver séparément

- `confirmed_fact`: information fournie ou confirmée par le candidat.
- `suggestion_pending_confirmation`: proposition rédactionnelle qui n'est pas encore un fait accepté.
- `proposed_future`: idée de projet qui n'a pas été réalisée.
- `completed` / `in_progress`: statut réel d'un projet confirmé.

Une formulation plus attractive peut améliorer la clarté, le vocabulaire et la mise en valeur des responsabilités. Elle ne peut pas inventer une expérience, un diplôme, une certification, un niveau de langue, un outil maîtrisé, une durée, un chiffre ou un résultat.

## Confirmations obligatoires

- Ajouter une expérience ou un projet : confirmation explicite des faits.
- Modifier une expérience : référence existante + correction confirmée.
- Supprimer une expérience, une rubrique ou une photo : confirmation explicite.
- Appliquer une adaptation à une offre : approbation des changements proposés.
- Exporter le PDF : validation de la dernière prévisualisation; le backend vérifie que la version du brouillon correspond toujours à l'aperçu.
- Photo : l'utilisateur choisit l'image dans l'application; le backend reçoit l'asset réel. Le modèle ne fabrique jamais un chemin ni un identifiant.

## Outils photo

`request_profile_photo_upload` déclenche le sélecteur de média ou la caméra dans l'application. Il ne signifie pas que la photo est déjà chargée.

`attach_latest_profile_photo` associe la dernière image importée et validée. `crop_profile_photo` applique seulement un recadrage approuvé dans l'interface. Le fichier original doit être conservé, sauf demande distincte et autorisée de suppression.

## RAG

La recherche dans les PDF et la base de références n'est pas incluse parmi les outils v3, conformément au périmètre demandé. Elle reste assurée par la base documentaire existante. Les résultats RAG servent de références de structure ou de style, jamais de faits à attribuer au candidat.

## Entraînement

Les données sont des scénarios synthétiques rédigés pour l'apprentissage. Elles ne sont pas des conversations réelles. Le JSONL `sft_*.jsonl` contient le champ `messages` au format conversationnel de type OpenAI. Avant fine-tuning, appliquer le template de conversation du modèle choisi (par exemple Qwen) avec ses déclarations de tools; ne pas supposer que le format brut est directement accepté par tous les modèles.

Les réponses des outils dans les exemples sont des sorties simulées; elles doivent être remplacées par les sorties du backend en production.

## Répartition

Chaque outil possède 12 exemples d'entraînement, 3 de validation et 3 de test. Les cas sans appel d'outil enseignent au modèle à demander une clarification ou à refuser une action non confirmée. Les workflows multi-étapes montrent comment attendre un résultat backend avant d'appeler l'outil suivant.
