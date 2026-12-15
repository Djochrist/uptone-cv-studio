# Rapport de livraison — AI CV Studio v1.2

## Périmètre ajouté

La version v1.2 complète la base v1.1 sans reconstruire la bibliothèque de PDF. La recherche documentaire dans les CV est donc volontairement exclue du catalogue d'outils de cette version.

## Résultats

- 23 définitions d'outils avec schémas JSON stricts.
- 414 exemples positifs de tool-calling (18 par outil).
- 24 exemples de sécurité où aucun outil ne doit être appelé sans précision, preuve ou confirmation.
- 10 workflows multi-étapes.
- 448 exemples conversationnels au total pour le SFT : 301 train, 73 validation et 74 test.

## Capacités couvertes

Lecture du brouillon, enregistrement de faits confirmés, questions de découverte d'expérience, vérification des qualités par des exemples, reformulation de puces, ajout/modification/suppression d'expériences, ajout de projets, plans de portfolio, modification/suppression de rubriques, choix du modèle, réorganisation, import/association/recadrage/retrait de photo, aperçu, export PDF, analyse d'offres et adaptation du CV à une offre.

## Sécurité et fidélité

Les suggestions restent séparées des faits confirmés. Les expériences, résultats chiffrés, qualifications, certifications et niveaux de langue ne doivent pas être inventés. Les outils à effets de bord exigent confirmation lorsque précisé dans les contrats. Les identifiants d'assets, d'aperçus et d'objets sont générés par le backend, jamais par le modèle.

## Limites

Les scénarios sont synthétiques et rédigés pour l'entraînement. Les résultats des outils dans les exemples sont illustratifs. Cette livraison contient les contrats et le dataset, mais pas l'implémentation opérationnelle des fonctions backend. Le dataset est un corpus de départ pour essais contrôlés, pas un corpus suffisant à lui seul pour une mise en production.
