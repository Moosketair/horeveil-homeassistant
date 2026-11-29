# Utiliser les événements Horéveil en temps réel

## Installer la préversion

Utilisez Home Assistant **2026.10.0 ou ultérieur** et un APK Horéveil Android compatible avec `horeveil_event` v1. Le candidat Android de cette bêta est **2.7.4 build 2**, révision **`3dd969964691`**. Le numéro de version seul ne distingue pas ce candidat.

Une fois la préversion publiée, ouvrez la fiche Horéveil dans HACS. Dans **⋮ → Retélécharger**, ouvrez le choix d’une autre version, puis sélectionnez explicitement **0.5.0-beta.1**. Actualisez les informations du dépôt si la préversion vient d’être publiée. Pour une première installation, ajoutez le [dépôt Horéveil](https://github.com/Moosketair/horeveil-homeassistant) comme dépôt personnalisé de type **Intégration**. [Sélection d’une version dans HACS](https://www.hacs.xyz/docs/use/repositories/dashboard/#downloading-a-specific-version-of-a-repository)

Redémarrez Home Assistant. Sur une installation existante, gardez l’entrée et l’association actuelles. Pour une installation manuelle, copiez `custom_components/horeveil` depuis l’archive source de la préversion dans la configuration Home Assistant, puis redémarrez. Pour revenir au canal stable, choisissez **0.4.0** dans HACS ou réinstallez son archive source.

## Autoriser le téléphone dans Home Assistant

1. Ouvrez Home Assistant en HTTPS avec un compte administrateur, puis ouvrez le panneau **Horéveil**. Au besoin, créez l’entrée dans **Paramètres → Appareils et services** et [associez le téléphone](../README.md#synchronisation-directe).
2. Sous **Téléphones associés**, repérez le téléphone. Dans **Réception des événements · entrée de destination**, choisissez l’entrée Horéveil à alimenter.
3. Cliquez sur **Enregistrer la réception**, puis **Confirmer**. Plusieurs téléphones peuvent partager la même destination. Pour retirer uniquement l’accès aux événements, choisissez **Désactivée**, puis enregistrez et confirmez.

## Activer le partage dans Android

1. Sur le téléphone associé, ouvrez **Réglages → Intégrations → Home Assistant → Événements en temps réel**.
2. Appuyez sur **Actualiser la disponibilité**, puis activez **Partager les événements**. Le partage démarre désactivé sur Android et dans le panneau Home Assistant. Le calendrier a son propre réglage.
3. Activez les familles souhaitées. **Événements de sonnerie** couvre les débuts, l’arrêt et le report. **Rappels et sauts** reprend la même sélection de catégories et réveils. **Événements de sieste** et **Changements de mode** ont leurs propres réglages, avec une sélection de catégories dédiée aux modes. Choisissez **Inclure les noms** et **Inclure le mode applicable** si vous souhaitez transmettre ces informations.

## Allumer une lumière sur un arrêt volontaire

1. Dans Home Assistant, ouvrez **Paramètres → Automatisations et scènes**, puis créez une automatisation.
2. Ajoutez un déclencheur. Choisissez l’entité **Événements Horéveil** de la destination, puis **Un événement a été reçu**. Dans **Type d’événement**, sélectionnez **Arrêt volontaire**.
3. Ajoutez l’action **Allumer la lumière**, ciblez la lumière voulue et enregistrez.
4. Arrêtez volontairement une sonnerie partagée après le début du son. Vérifiez l’allumage et l’historique d’exécution de l’automatisation. Le fait reçu indique l’arrêt de la sonnerie. Le lever de la personne reste inconnu.

## Accepter les événements tardifs

Dans les réglages du téléphone associé, cochez **Accepter les événements tardifs**, puis enregistrez et confirmez. L’option démarre décochée. Un événement peut déclencher normalement jusqu’à 30 secondes incluses. Au-delà de 30 secondes et jusqu’à 120 secondes incluses, il peut déclencher si cette option est active. Son attribut `delivery` vaut alors `late`. Après 120 secondes, ou dès la première échéance sonore du rappel ou du report, le fait expire.

Une coupure réseau et les délais de reprise Android ou WorkManager peuvent faire manquer cette fenêtre. Les faits survenus avant le premier déverrouillage après redémarrage restent sur le téléphone. [Limitations connues](RELEASE_0.5.0-beta.1.md#limites-connues)
