# Horéveil Home Assistant 0.6.0-beta.3

Préversion pour Home Assistant Core 2026.10.0 ou ultérieur. Une seule installation HACS de type **Intégration** fournit les quatre cartes Horéveil. Les cartes lisent les données partagées de l’installation sélectionnée.

| Carte | Affichage |
| --- | --- |
| **Prochain réveil** | Prochaine heure cible connue, avec trois formats et des options pour la date, le premier son et les autres détails disponibles. |
| **Mes réveils** | Réveils autorisés, triés par prochaine occurrence connue. Un réveil partagé sans occurrence peut figurer dans la liste. Une activation individuelle inconnue reste distincte d’une période couverte sans occurrence. |
| **Planning Horéveil** | Occurrences regroupées par date cible sur 1, 3, 7, 14 ou 30 jours civils. Une journée vide et couverte se distingue d’une couverture partielle ou d’une date hors fenêtre. |
| **Synthèse Horéveil** | Nombre d’occurrences restantes aujourd’hui, demain ou sur sept jours, avec les informations de réception et de validité disponibles. Un nombre partiel est annoncé comme nombre connu. |

Les cartes utilisent les thèmes du tableau de bord. Une prévision récente renseigne sur la réception de données. Le statut de connexion du téléphone reste inconnu.

## Mettre à jour avec HACS

1. Sauvegardez Home Assistant.
2. Dans **HACS → Horéveil → Retélécharger**, sélectionnez **0.6.0-beta.3** dans les préversions. Pour une première installation, ajoutez `Moosketair/horeveil-homeassistant` comme dépôt personnalisé de type **Intégration** et choisissez cette préversion.
3. Redémarrez Home Assistant en conservant l’entrée Horéveil et son appairage, puis rechargez le tableau de bord. Les ressources Lovelace se chargent automatiquement.
4. Passez le tableau de bord en mode édition. Choisissez **Ajouter une carte**, recherchez **Horéveil**, puis sélectionnez la carte. Choisissez le téléphone source et, selon les données disponibles, filtrez par catégorie et réveil. Utilisez l’aperçu pour régler le titre, l’icône, les informations visibles et les options propres à la carte, puis enregistrez.

Les cartes utilisent le partage de prévisions de l’installation associée. Selon la couverture et les autorisations, une donnée peut être indisponible, expirée ou retirée. Si vous revenez à **0.6.0-beta.2**, retirez les cartes des tableaux de bord concernés avant de retélécharger cette version, puis redémarrez en gardant l’entrée Horéveil.

## Corrections depuis la beta.2

- Une condition d’absence exige une catégorie compatible commune lorsque les filtres désignent un réveil et un mode précis. Des filtres incompatibles ne peuvent plus valider une absence.
- Les cartes suivent la date de l’heure cible, y compris si le premier son est la veille. Les options de l’éditeur se rafraîchissent aux bornes de validité et lors du retour au premier plan.
- Le catalogue reste isolé par installation. Le retrait du partage retire les données concernées de la projection. Recorder exclut notamment le nouvel attribut privé `alarms` du capteur de projection.

## Réserves réseau

- **Core 2026.10.0.** Après une coupure complète du navigateur, Home Assistant peut tenter de retirer un abonnement de notifications de la connexion précédente. Core peut répondre `not_found / Subscription not found`. Le rejet a aussi été reproduit avec une carte Markdown native seule. Certains essais ont affiché temporairement **Erreur de configuration** lors d’un rechargement immédiat. Le parcours de suspension et reprise WebSocket contrôlées passe.
- **Core 2026.12.0.** Un essai avec coupure pendant le rafraîchissement du registre natif des appareils a produit `Connection lost` (code 3). La recette finale passe lorsque ce rafraîchissement se termine avant la coupure. Ce résultat couvre ce scénario de recette.

[English release notes](RELEASE_0.6.0-beta.3.en.md) · [Rapport de qualification](MACRO_LOT_05.md) · [Guide des conditions et déclencheurs](DECLENCHEURS_AVANCES.md)
