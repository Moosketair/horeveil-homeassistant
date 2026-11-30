# Horéveil pour Home Assistant 0.5.1-beta.1

Cette préversion requiert **Home Assistant 2026.10.0** ou ultérieur. Le catalogue est pris en charge par Horéveil Android **2.7.4 build 2**, révision embarquée **`d28519f3fb74`**. Le partage des événements et la synchronisation du catalogue demandent une activation dans Android. La réception des événements doit aussi être autorisée pour le téléphone dans le panneau Horéveil de Home Assistant. [Installation et activation](GUIDE_EVENEMENTS_TEMPS_REEL.md)

## Nouveautés

- Synchronisation automatique du catalogue Android par HTTPS signé, indépendamment du calendrier. Une fois le partage activé, Android transmet les catégories, réveils et modes autorisés.
- Appareils par téléphone et par catégorie partagée, et entité événementielle individuelle par catégorie. L’entité globale par entrée conserve son identité et ses automatisations.
- Déclencheurs d’appareil natifs avec filtres par catégorie et par réveil. Pour un événement de réveil, le **Mode actif** correspond au mode de sa catégorie au moment du fait, y compris pour un réveil sans mode de rattachement. Pour un changement de mode, utilisez **Nouveau mode**.
- Conservation des règles lors d’un renommage et des références techniques lorsqu’un élément est retiré. Une référence retirée reste inactive, même en présence d’un nouvel homonyme.
- Le calendrier signé et les webhooks locaux historiques restent disponibles. Les anciens APK compatibles avec les événements v1 peuvent continuer à alimenter l’entité globale sur les flux historiques.

Pour créer une règle ciblée, ouvrez **Ajouter un déclencheur → Par type → Appareil → Horéveil**. Le guide illustre l’arrêt d’un réveil précis, l’arrêt de tous les réveils Travail, le report en mode Nuit et le passage vers un nouveau mode. Il explique aussi le déclencheur natif de l’entité globale. [Exemples d’automatisations](GUIDE_EVENEMENTS_TEMPS_REEL.md#créer-un-déclencheur-dappareil-horéveil)

## Limites connues

- Les listes ne se rechargent pas en cascade. Les filtres se combinent par ET. Une combinaison incompatible reste inactive.
- Les vrais noms sont facultatifs. Les utilisateurs Home Assistant autorisés à accéder aux choix de l’éditeur peuvent les voir si vous les partagez. Les noms déjà reçus peuvent subsister dans Recorder, les traces ou les sauvegardes.
- Le retrait distant prend effet quand Home Assistant l’acquitte. Pendant une coupure réseau, un envoi déjà parti peut encore arriver avant cet acquittement.
- Les événements peuvent expirer pendant une coupure réseau ou un retard d’Android. La fenêtre ordinaire est de 30 secondes. L’option tardive la porte jusqu’à 120 secondes, sous réserve de l’échéance propre à un report ou à un rappel. Les faits survenus avant le premier déverrouillage après redémarrage restent locaux.
- La recette physique complète du dernier APK reste à effectuer, notamment pour le Doze prolongé et le Direct Boot réel. Le retour direct depuis une base Android Room 22 vers une application utilisant Room 21 est hors prise en charge.

[Contrat du catalogue](CATALOGUE_EVENEMENTS_V1.md) · [Contrat des événements](EVENEMENTS_TEMPS_REEL.md) · [Contrat du calendrier](CALENDAR_SNAPSHOT_SCHEMA_V1.md)
