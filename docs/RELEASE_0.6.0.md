# Horéveil Home Assistant 0.6.0

Version stable pour Home Assistant Core 2026.10.0 ou ultérieur. Elle reprend la version 0.6.0-beta.3 à l’identique sur le plan fonctionnel. Une seule installation HACS de type **Intégration** fournit les quatre cartes Horéveil. Les cartes lisent les données partagées de l’installation sélectionnée.

| Carte | Affichage |
| --- | --- |
| **Prochain réveil** | Prochaine heure cible connue, avec trois formats et des options pour la date, le premier son et les autres détails disponibles. |
| **Mes réveils** | Réveils autorisés, triés par prochaine occurrence connue. Un réveil partagé sans occurrence peut figurer dans la liste. Une activation individuelle inconnue reste distincte d’une période couverte sans occurrence. |
| **Planning Horéveil** | Occurrences regroupées par date cible sur 1, 3, 7, 14 ou 30 jours civils. Une journée vide et couverte se distingue d’une couverture partielle ou d’une date hors fenêtre. |
| **Synthèse Horéveil** | Nombre d’occurrences restantes aujourd’hui, demain ou sur sept jours, avec les informations de réception et de validité disponibles. Un nombre partiel est annoncé comme nombre connu. |

Les cartes utilisent les thèmes du tableau de bord. Une prévision récente renseigne sur la réception de données. Le statut de connexion du téléphone reste inconnu.

## Mettre à jour avec HACS

1. Sauvegardez Home Assistant.
2. Depuis **0.4.0** ou **0.6.0-beta.3**, ouvrez **HACS → Horéveil → Retélécharger** et sélectionnez explicitement **0.6.0**. HACS 2.0.5 peut proposer en priorité une préversion si leur affichage est activé. Si l’option est disponible, désactivez l’affichage des préversions pour revenir au canal stable. Pour une première installation, ajoutez `Moosketair/horeveil-homeassistant` comme dépôt personnalisé de type **Intégration** et choisissez **0.6.0**.
3. Redémarrez Home Assistant en conservant l’entrée Horéveil, les appairages, les entités, vos automatismes et la configuration des tableaux de bord. Rechargez le tableau de bord. Les ressources Lovelace se chargent automatiquement.
4. Si vous ajoutez une carte, passez le tableau de bord en mode édition. Choisissez **Ajouter une carte**, recherchez **Horéveil**, puis sélectionnez la carte. Choisissez le téléphone source et, selon les données disponibles, filtrez par catégorie et réveil. Utilisez l’aperçu pour régler le titre, l’icône, les informations visibles et les options propres à la carte, puis enregistrez.

Après le redémarrage, vérifiez l’appairage en place, le calendrier, les automatismes existants et l’affichage des cartes avec les données partagées. Selon la couverture et les autorisations, une donnée peut être indisponible, expirée ou retirée. Pour revenir à **0.4.0**, gardez une copie de la configuration de vos cartes et retirez-les des tableaux de bord concernés avant de retélécharger cette version. Le retour à **0.6.0-beta.3** utilise les mêmes cartes.

## Depuis la stable 0.4.0

- L’intégration reçoit les événements en temps réel sur la connexion HTTPS signée. Les étapes suivantes ont ajouté les déclencheurs d’appareil, les capteurs d’état et de mode, ainsi que les calendriers par catégorie. [Événements en temps réel](RELEASE_0.5.0-beta.1.md) · [Capteurs de mode](RELEASE_0.5.2-beta.3.md)
- Les automatismes avancés utilisent les prévisions ou les événements réels. La couverture v2 peut maintenir une action différée tant que son échéance reste valide. La condition d’absence exige une fenêtre partagée et couverte. [Automatismes avancés](RELEASE_0.5.3-beta.1.md) · [Guide des conditions et déclencheurs](DECLENCHEURS_AVANCES.md)
- Les diagnostics locaux et les sélecteurs de réveil ont évolué. La série 0.6 a retiré les sondes expérimentales de pilotage via Companion et clarifié les déclencheurs natifs, dont le début de sonnerie normal ou progressif. [Diagnostics](RELEASE_0.5.4-beta.1.md) · [Sélecteurs](RELEASE_0.5.4-beta.2.md) · [Consolidation](RELEASE_0.6.0-beta.1.md) · [Déclencheurs natifs](RELEASE_0.6.0-beta.2.md)
- La beta.3 introduit les cartes Lovelace et corrige la condition d’absence avec filtres incompatibles. [Notes de la beta.3](RELEASE_0.6.0-beta.3.md)

## Corrections depuis la beta.2

- Une condition d’absence exige une catégorie compatible commune lorsque les filtres désignent un réveil et un mode précis. Des filtres incompatibles ne peuvent plus valider une absence.
- Les cartes suivent la date de l’heure cible, y compris si le premier son est la veille. Les options de l’éditeur se rafraîchissent aux bornes de validité et lors du retour au premier plan.
- Le catalogue reste isolé par installation. Le retrait du partage retire les données concernées de la projection. Recorder exclut notamment le nouvel attribut privé `alarms` du capteur de projection.

## Réserves réseau

- **Core 2026.10.0.** Après une coupure complète du navigateur, Home Assistant peut tenter de retirer un abonnement de notifications de la connexion précédente. Core peut répondre `not_found / Subscription not found`. Le rejet a aussi été reproduit avec une carte Markdown native seule. Certains essais ont affiché temporairement **Erreur de configuration** lors d’un rechargement immédiat. Le parcours de suspension et reprise WebSocket contrôlées passe.
- **Core 2026.12.0.** Un essai avec coupure pendant le rafraîchissement du registre natif des appareils a produit `Connection lost` (code 3). La recette finale passe lorsque ce rafraîchissement se termine avant la coupure. Ce résultat couvre ce scénario de recette.

[English release notes](RELEASE_0.6.0.en.md) · [Rapport de qualification](MACRO_LOT_05.md) · [Guide des conditions et déclencheurs](DECLENCHEURS_AVANCES.md)
