# Horéveil Home Assistant 0.5.2-beta.3

[English](RELEASE_0.5.2-beta.3.en.md)

Cette préversion requiert **Home Assistant 2026.10.0 ou ultérieur**. Les entités d’état restent compatibles avec les APK qui prennent en charge `horeveil_state` v1, dont la révision Android `4c2087459586` du lot 01.S.

- **Mode sélectionné** est un nouveau capteur visible par catégorie. Il affiche le nom partagé, **Aucun** si la catégorie n’a aucune sélection ou **Nom non partagé** si le mode sélectionné a été transmis sans nom. Une configuration indisponible rend le capteur indisponible. Le filtrage peut être désactivé avec un mode toujours sélectionné.
- **Identifiant du mode sélectionné** est le capteur existant. Ses identifiants, ses UUID et la valeur `none` sont conservés pour les automatisations. Les nouvelles entrées de registre du capteur technique sont masquées et actives. Les installations existantes conservent leurs choix de visibilité et leurs personnalisations.

Les noms partagés peuvent être enregistrés dans l’activité et l’historique selon les réglages et la rétention de Recorder. Quand Home Assistant reçoit le retrait du partage, le capteur courant n’affiche plus l’ancien nom. Les noms déjà enregistrés restent soumis à la rétention de l’instance.

Un mode nommé « Aucun » peut avoir le même libellé principal que l’absence de sélection. Home Assistant peut aussi traiter les textes `unknown`, `unavailable`, `no_mode_selected` et `mode_name_not_shared` comme des états spéciaux ou des clés de traduction. La valeur brute du nom est conservée. L’attribut `mode_name` donne le nom littéral et `selection_status` distingue une sélection nommée, une sélection sans nom partagé et l’absence de sélection.

Pour la mise à jour, gardez l’entrée et l’association existantes. [Guide des deux capteurs et masquage manuel](GUIDE_EVENEMENTS_TEMPS_REEL.md#lire-le-mode-sélectionné-et-les-absences) · [Notes de la bêta 2](RELEASE_0.5.2-beta.2.md)
