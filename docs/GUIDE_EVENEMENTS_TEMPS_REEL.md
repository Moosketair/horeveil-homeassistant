# Utiliser les événements Horéveil en temps réel

## Installer la préversion

Utilisez Home Assistant **2026.10.0 ou ultérieur**. Pour le catalogue, utilisez l’APK Horéveil Android **2.7.4 build 2**, révision **`d28519f3fb74`**, ou une version qui prend en charge `horeveil_catalog` v1. Le numéro de version seul ne distingue pas ce candidat. Un ancien APK compatible avec `horeveil_event` v1 permet d’utiliser l’entité globale sur un flux qui n’a jamais négocié le catalogue.

Une fois la préversion publiée, ouvrez la fiche Horéveil dans HACS. Dans **⋮ → Retélécharger**, ouvrez le choix d’une autre version, puis sélectionnez **0.5.2-beta.3**. Actualisez les informations du dépôt si nécessaire. Pour une première installation, ajoutez le dépôt Horéveil comme dépôt personnalisé de type **Intégration**. Les entités d’état exigent un APK qui prend en charge `horeveil_state` v1. [Notes de la préversion](RELEASE_0.5.2-beta.3.md) · [Sélection d’une version dans HACS](https://www.hacs.xyz/docs/use/repositories/dashboard/#downloading-a-specific-version-of-a-repository)

Redémarrez Home Assistant. Sur une installation existante, gardez l’entrée et l’association actuelles. Pour une installation manuelle, copiez `custom_components/horeveil` depuis l’archive source de la préversion dans la configuration Home Assistant, puis redémarrez. Pour revenir au canal stable, choisissez **0.4.0** dans HACS ou réinstallez son archive source.

## Autoriser le téléphone dans Home Assistant

1. Ouvrez Home Assistant en HTTPS avec un compte administrateur, puis ouvrez le panneau **Horéveil**. Au besoin, créez l’entrée dans **Paramètres → Appareils et services** et [associez le téléphone](../README.md#synchronisation-directe).
2. Sous **Téléphones associés**, repérez le téléphone. Dans **Réception des événements et des états · entrée de destination**, choisissez l’entrée Horéveil à alimenter.
3. Cliquez sur **Enregistrer la réception**, puis **Confirmer**. Plusieurs téléphones peuvent partager la même destination. Pour retirer uniquement l’accès aux événements, choisissez **Désactivée**, puis enregistrez et confirmez.

## Activer le partage dans Android

1. Sur le téléphone associé, ouvrez **Réglages → Intégrations → Home Assistant → Événements en temps réel**.
2. Appuyez sur **Actualiser la disponibilité**, puis activez **Partager les événements**. Le partage démarre désactivé sur Android et dans le panneau Home Assistant. Le calendrier a son propre réglage.
3. Activez les familles souhaitées. **Événements de sonnerie** couvre les débuts, l’arrêt et le report. **Rappels et sauts** reprend la même sélection de catégories et réveils. **Événements de sieste** et **Changements de mode** ont leurs propres réglages, avec une sélection de catégories dédiée aux modes. Choisissez **Inclure les noms** et **Inclure le mode applicable** si vous souhaitez transmettre ces informations.

## Activer le catalogue dans Android

Dans **Événements en temps réel**, activez explicitement **Synchroniser le catalogue**. Le téléphone synchronise ensuite automatiquement les catégories, les réveils et les modes autorisés, indépendamment du calendrier. Les vrais noms sont facultatifs et les comptes Home Assistant qui peuvent accéder aux choix des déclencheurs peuvent les voir. Quand le partage des noms est désactivé, les menus utilisent des alias stables. Attendez la confirmation de la synchronisation avant de créer des règles ciblées. Un retrait à distance prend effet lorsque Home Assistant l’acquitte.

## Lire le mode sélectionné et les absences

**Mode sélectionné** affiche le nom partagé, **Aucun** pour une configuration sans sélection ou **Nom non partagé** si la sélection existe sans nom partagé. Une sélection mémorisée peut subsister quand le filtrage est désactivé. Si la configuration est indisponible, le capteur devient indisponible. Dans les données d’état, `selection_status` distingue `named`, `no_mode_selected` et `mode_name_not_shared`. Pour un nom partagé, `mode_name` donne le texte exact. Un mode nommé « Aucun » a le même texte en tête du capteur que l’absence de sélection. Les chaînes réservées par Home Assistant, comme `unknown` et `unavailable`, peuvent s’afficher comme des états spéciaux. Les attributs permettent de distinguer ces cas dans les détails et les automatisations.

**Identifiant du mode sélectionné** conserve l’UUID ou `none`. Les règles existantes conservent leurs références à l’entité et à ses états. Le capteur technique est actif et masqué par défaut pour les nouvelles entrées de registre. À la mise à jour, les préférences existantes sont conservées. Pour le masquer, ouvrez ses réglages d’entité et désactivez **Visible** en laissant l’entité activée.

Le capteur lisible utilise le consentement de partage des noms d’Android. Recorder peut conserver les noms partagés dans l’activité et l’historique selon les réglages et la rétention de l’instance. Dès réception d’une projection qui retire le partage des noms, le capteur affiche **Nom non partagé** si un mode reste sélectionné. Les noms déjà enregistrés restent soumis à la rétention de Home Assistant.

**Prochaine fin d’absence** indique la première échéance parmi les absences actuellement actives. Si deux absences se chevauchent, la première peut prendre fin pendant que l’autre reste active. L’échéance est la borne de fin exclusive de la période civile dans le fuseau du téléphone. Le capteur de prochaine absence indique le début d’une période future.

## Créer un déclencheur d’appareil Horéveil

Dans **Paramètres → Automatisations et scènes**, créez une automatisation, puis suivez **Ajouter un déclencheur → Par type → Appareil → Horéveil**. Choisissez directement l’appareil **Travail** ou **Personnel** pour limiter les menus Réveil et Mode à cette catégorie. Pour couvrir plusieurs catégories ou téléphones, choisissez l’appareil global Horéveil ou un téléphone.

L’éditeur natif recharge les listes lorsque l’appareil ou le type change. Sur l’appareil global et les téléphones, changer le filtre **Catégorie** conserve les autres listes et les valeurs déjà sélectionnées. La nouvelle aide du champ **Catégorie** indique le parcours par l’appareil de catégorie. Les filtres se combinent par ET et une combinaison incompatible reste inactive. Pour la corriger, sélectionnez une valeur compatible ou réglez le filtre devenu inutile sur **Tous**.

| Exemple | Appareil et filtres |
| --- | --- |
| Allumer la lumière à l’arrêt volontaire du réveil Bureau | Choisissez la catégorie **Travail**, le type **Arrêt volontaire** et le réveil **Bureau**. |
| Ouvrir les volets à l’arrêt volontaire de tous les réveils Travail | Choisissez la catégorie **Travail**, le type **Arrêt volontaire**, puis **Tous** pour le réveil et le mode. |
| Garder une veilleuse allumée en cas de report lorsque Nuit est actif | Choisissez la catégorie concernée, le type **Report**, puis **Nuit** dans **Mode actif**. |
| Éteindre une lampe au passage vers Nuit | Choisissez la catégorie concernée, le type **Changement de mode**, puis **Nuit** dans **Nouveau mode**. |

Les règles enregistrent les identifiants des éléments. Un renommage actualise les libellés et conserve la règle. Une référence retirée s’affiche comme **Indisponible** et reste inactive, même si un nouvel élément porte le même nom.

### Nom du téléphone dans les choix

Le nom personnalisé saisi dans le registre des appareils Home Assistant est prioritaire. Si aucun nom n’y est défini, le libellé du panneau Horéveil apparaît lorsque le catalogue autorise le partage des noms. Un alias stable prend le relais si ce libellé est absent ou si le partage est désactivé. Les noms uniques, comme **Soir**, restent courts. Les homonymes peuvent s’afficher comme **Travail · Mobile Atelier** et **Travail · Mobile Bureau**.

La synchronisation du nom personnalisé configuré dans Android sera étudiée en 0.5.2. L’APK actuel reste compatible.

## Utiliser l’entité événementielle globale

Le déclencheur natif **Un événement a été reçu** sur **Événements Horéveil** écoute les événements de toute l’entrée selon le type choisi. Le déclencheur d’appareil Horéveil permet de cibler un téléphone ou une catégorie et d’appliquer les filtres du catalogue. Conservez les règles globales existantes si leur périmètre vous convient. Si une même règle combine volontairement plusieurs déclencheurs qui correspondent au même fait, elle peut être exécutée plusieurs fois.

1. Dans Home Assistant, ouvrez **Paramètres → Automatisations et scènes**, puis créez une automatisation.
2. Ajoutez un déclencheur. Choisissez l’entité **Événements Horéveil** de la destination, puis **Un événement a été reçu**. Dans **Type d’événement**, sélectionnez **Arrêt volontaire**.
3. Ajoutez l’action **Allumer la lumière**, ciblez la lumière voulue et enregistrez.
4. Arrêtez volontairement une sonnerie partagée après le début du son. Vérifiez l’allumage et l’historique d’exécution de l’automatisation. Le fait reçu indique l’arrêt de la sonnerie. Le lever de la personne reste inconnu.

## Accepter les événements tardifs

Dans les réglages du téléphone associé, cochez **Accepter les événements tardifs**, puis enregistrez et confirmez. L’option démarre décochée. Un événement peut déclencher normalement jusqu’à 30 secondes incluses. Au-delà de 30 secondes et jusqu’à 120 secondes incluses, il peut déclencher si cette option est active. Son attribut `delivery` vaut alors `late`. Après 120 secondes, ou dès la première échéance sonore du rappel ou du report, le fait expire.

Une coupure réseau et les délais de reprise Android ou WorkManager peuvent faire manquer cette fenêtre. Les faits survenus avant le premier déverrouillage après redémarrage restent sur le téléphone. [Limites connues](RELEASE_0.5.1-beta.1.md#limites-connues)
