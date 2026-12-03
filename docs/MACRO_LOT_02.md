# Horéveil · Macro-lot 02 · Déclencheurs avancés

Ce rapport décrit la première intervention en v1. [Consulter la qualification commune du contrat v2](MACRO_LOT_02_QUALIFICATION_V2.md).

**Verdict partiel.** Les automatisations avancées sont développées sur la branche locale `codex/0.5.3-declencheurs-avances`, issue de `49633bd44beedafb9bd72e14d4544c653829b03b` (0.5.2-beta.3). Le code candidat et sa recette reproductible sont au commit `77cb9d6d658d4bd89b70bfec3d8601406914e87f`. Le manifeste reste en 0.5.2-beta.3. Les garanties demandées après le renouvellement des prévisions et pour l’absence de réveil sur les périmètres incomplets demandent une décision de contrat. La branche sert à la recette locale.

## Déclencheurs et conditions

| Dans l’éditeur natif | Source et point de départ |
| --- | --- |
| Avant l’heure cible prévue du réveil | Prévision signée, cible moins le décalage. |
| Avant le premier son prévu | Prévision signée, premier son moins le décalage. |
| À l’heure cible prévue du réveil | Prévision signée, cible. |
| Après l’heure cible prévue du réveil | Prévision signée, cible plus le décalage. L’occurrence doit rester présente dans la dernière projection valide. |
| Après le début réel de la sonnerie | `alarm_started` ou `alarm_progressive_started`, depuis `sound_started_at`. |
| Après l’arrêt volontaire du réveil | `alarm_dismissed`, depuis l’heure de confirmation `occurred_at`. |
| Après un report confirmé | `alarm_snoozed`, depuis l’heure de réarmement confirmé `occurred_at`. |
| Après la fin du compte à rebours de sieste | `nap_finished`, depuis `occurred_at`. |
| Un réveil est prévu dans la durée indiquée | Au moins une cible correspondante dans une prévision valide et dans la durée demandée. |
| Aucun réveil n’est prévu dans la durée indiquée | Aucune cible correspondante pour une catégorie explicitement partagée et couverte. En cas d’incertitude, la condition échoue. |

Une prévision peut fonctionner téléphone en veille. Son heure reste une estimation de l’horaire du réveil. Les événements réels conservent leur vérification de fraîcheur et leur ordre de réception. À zéro seconde, la règle réagit lors de l’acceptation, y compris si l’option serveur permet un fait tardif. Avec un décalage positif, le fait doit être accepté avant sa nouvelle échéance. Le rattrapage porte sur les échéances déjà connues localement. Un fait arrivé après son échéance décalée suit uniquement la politique de réception historique pour les déclencheurs historiques ou immédiats.

## Réglage graphique

1. Dans l’éditeur d’automatisation, choisissez un élément **Appareil**. Sélectionnez l’appareil du téléphone ou de la catégorie Horéveil. Choisissez le déclencheur ou la condition dans sa liste.
2. Sélectionnez un réveil par son nom ou son alias. Depuis l’appareil de catégorie, les choix sont limités à cette catégorie. Sur le téléphone, les listes de filtres sont indépendantes. Les filtres se cumulent.
3. Renseignez le décalage de 0 à 24 heures à la seconde près, puis l’action de votre choix. Le déclencheur à l’heure cible n’a pas de décalage. La **Tolérance de rattrapage** à zéro ou vide ignore les échéances manquées. Une durée positive autorise une reprise locale dans cette limite, jusqu’à 24 heures.

Pour une cible à 04 h 00 et un premier son à 03 h 45, un chauffage prévu 30 minutes avant la cible part à 03 h 30. Un éclairage 10 minutes avant le premier son part à 03 h 35. L’arrêt volontaire peut commander une autre action quelques secondes après la confirmation.

Les prévisions utilisent l’identifiant d’alarme extrait de `UUID/date nominale`. Le renommage conserve l’identité. Le choix du téléphone ou de la catégorie conserve son périmètre. Un déplacement hors d’une catégorie sélectionnée rend cette règle inapplicable. Les choix globaux qualifient les homonymes par catégorie ou téléphone. Les noms et les alias ne servent qu’à l’affichage. Les prévisions rendent le choix **Sans catégorie** possible. En temps réel, ce choix exige un catalogue autorisé qui confirme le rattachement. Le mode prévisionnel est la sélection effective publiée pour la catégorie. Un mode mémorisé alors que le filtrage est désactivé équivaut à **Aucun**. Sans partage de configuration, le mode d’une catégorie reste inconnu. L’absence de `active_mode_id` dans un événement n’atteste pas l’absence de mode. La sieste se sélectionne au niveau du téléphone ou de l’entrée.

## Sources et planification

- `horeveil_state` v1 fournit `sound_start`, `target_at`, les identités de catégories et de réveils, le mode configuré, la fin de couverture et la date d’expiration. Le calendrier historique `calendar_snapshot` v1 utilise la même identité Android mais un partage et un périmètre distincts. Il conserve son comportement.
- `horeveil_catalog` v1 fournit les sélections et autorisations des faits réels. Les rapprochements emploient l’association, le flux et les UUID. Les modes du catalogue peuvent compléter la liste des modes prévisionnels pour les catégories partagées. `horeveil_event` v1 fournit les instants métier, les occurrences, les épisodes et les événements. L’APK qualifié 2.7.4 build 2, révision `4c2087459586`, produit les formats lus par cette branche.
- Le moteur utilise un timer UTC ponctuel par entrée. Le renouvellement des projections, l’arrivée d’un fait accepté et l’attachement ou le retrait d’une règle provoquent le recalcul. Les index par cible, premier son, catégorie et réveil servent à trouver la prochaine échéance pertinente. La date civile du téléphone n’est jamais recalculée par Home Assistant. Minuit, les changements d’heure et les changements de fuseau suivent les nouveaux instants UTC publiés.
- Les projections de remplacement décident de la prochaine échéance en cas de modification, de retrait de partage, de mode, d’absence, de saut ou d’exception. Un événement de saut ou de report accepté invalide aussi l’ancienne prévision de cette occurrence jusqu’à une projection qui lui est postérieure. Un report ne redéclenche pas une anticipation déjà consommée pour le même jour nominal. Les nouveaux épisodes et reports successifs peuvent alimenter séparément les règles liées aux événements réels.
- La validité du calendrier, sa couverture et la fraîcheur des états instantanés ont des bornes distinctes. La prévision expire même si ses dates sont encore couvertes. Le moteur ne lit pas le Recorder. Le changement de route ou la dissociation invalident les sources concernées. HA connaît une modification Android quand il reçoit un nouvel état autorisé.

## Redémarrage, retards et stockage

Le moteur retrouve le futur à partir de la projection restaurée. Un retard du timer de cinq secondes au plus est considéré comme normal si l’échéance était armée. Au-delà, seule la tolérance configurée permet une reprise. La reprise prévisionnelle exige une preuve locale d’armement dans la même génération de consentement et une occurrence que la dernière projection confirme encore. Un rechargement d’automatisation détache ses déclencheurs. Une échéance passée pendant ce détachement est traitée comme ambiguë et écartée. Une nouvelle règle ne relit pas les anciennes dates.

Un Store privé et hors sauvegarde HA conserve la preuve d’armement des règles ayant un rattrapage, les échéances réelles acceptées en attente, et les empreintes des faits consommés. Les échéances réelles sont revalidées contre la génération du catalogue courant et supprimées au plus tard 24 heures après leur échéance. Un décalage réel exige une génération négociée que le récepteur sait revalider. Les anciens clients restent compatibles pour les événements immédiats. Les empreintes prévisionnelles et confirmations de saut ou report sont bornées à 92 jours. Les preuves d’armement expirent avec leur projection. Le Store exclut les noms et secrets. Les valeurs techniques déjà écrites dans les traces Home Assistant suivent la politique de traces du serveur.

La déduplication utilise l’identité d’automatisation, le déclencheur configuré et le fait consommé. Deux règles identiques dans des automatisations distinctes sont indépendantes. Dans la même automatisation, utilisez des identifiants de déclencheur distincts pour deux configurations par ailleurs identiques. Une action déjà lancée n’est jamais annulée. La réservation est confirmée avant l’appel de l’automatisation. Une interruption entre les deux peut perdre une action. Cette séquence ne garantit pas une exécution exactement une fois.

Le récepteur enregistre son curseur avant de publier le fait. L’enregistrement de l’échéance réelle ou de l’invalidation d’un saut ou report intervient ensuite dans le planificateur. Un arrêt brutal entre les deux écritures peut perdre cette information locale. Une nouvelle projection autorisée remet le calendrier en cohérence.

## Limites à résoudre

**Après la cible.** Android retire légitimement les occurrences passées lors d’une publication. Le contrat ne permet pas de distinguer cette disparition d’une désactivation, suppression, exception, ou d’un retrait pertinent. Cette branche abandonne le différé lorsque la nouvelle projection retire l’occurrence. Si la projection reste valide et conserve la ligne, le différé fonctionne et peut survivre à un redémarrage.

**Condition négative.** Le contrat v1 fournit une fenêtre indexée sur le premier son. Un crescendo déjà commencé avant la production peut manquer à la projection. Pour prouver une absence par cible, la branche attend que la borne de risque de 24 heures du contrat soit passée. Elle exige une catégorie explicitement partagée, une fenêtre entièrement couverte et un mode connu si la règle en demande un. Le partage des réveils sans catégorie ne figure pas dans le corps. Une liste vide ne permet donc pas de prouver leur absence, ni l’absence sur le périmètre global qui les inclut.

**Passation Android proposée.** Ajouter à la projection signée, par décision distincte, une déclaration explicite des périmètres couverts, y compris sans catégorie, et une borne basse de complétude en heure cible. Pour les différés, ajouter un mécanisme autorisé par occurrence qui distingue sortie naturelle et retrait, sur au moins 24 heures après la cible. Inclure la même identité d’occurrence, la dernière cible confirmée et l’état terminal pertinent. Le mécanisme doit conserver le retrait effectif du partage, y compris après reconnexion ou rétablissement du flux. Garder les anciennes projections compatibles et les comportements prudents de la v1 en l’absence de ces indications.

## Qualification

Les tests Python et l’éditeur utilisent des associations synthétiques isolées. La qualification physique du lot 01.S sur Galaxy S25+ et 0.5.2-beta.3 est acquise selon la validation de pilotage. La recette physique du lot 02 reste distincte. La branche Android `main` est à `f81d5ccd772b3f33c614f1bb35ba1ab1b34a30ee` et le fichier APK local conserve l’empreinte SHA-256 `3C425F739833163E5056855AC58D3D9578EFC406768CFAE436C224F894E9351E`. Les références publiques vérifiées de Home Assistant sont la bêta 3 de départ et `main` à `c7fb6a2abe2e7d841e2fc0f0a5bed8a3e7ea0154`.

| Vérification | Résultat |
| --- | --- |
| Suite Python 3.14 historique | 111 tests réussis. |
| Horloge contrôlée et Store simulé, Core 2026.10.0 et 2026.11.2 | 12 tests réussis sur chaque version. Les cas couvrent les quatre références prévisionnelles et les quatre déclencheurs réels, la sonnerie progressive, les durées, le renommage, les filtres, la fraîcheur, le saut, les consentements, le rattrapage après restauration du moteur et le réarmement après un recalcul sans écriture. |
| Éditeur natif et actions sur Core isolé | Réussite sur les deux versions de Core et leurs frontends respectifs. Les brouillons et les actions virtuelles sont préparés via l’API native. Les nouveaux types, filtres et durées sont sélectionnés puis enregistrés dans l’éditeur. Les deux anticipations allument leurs sorties virtuelles à l’horloge contrôlée. Un arrêt signé allume la sortie historique à la réception puis la sortie différée quatre secondes après le fait. Le même événement envoyé deux fois reste dédupliqué. La condition d’absence à huit heures permet l’action manuelle de recette. |
| Charge synthétique | 18 000 occurrences, 120 règles, un timer, 36 781 octets JSON pour les preuves. Recalcul à froid de 6,4 à 6,5 ms et médiane de 2,8 ms sur sept recalculs par version. Mesure en mémoire sur la machine de recette avec Store simulé. |

### Audits indépendants

Deux cycles de correction et de contre-audit consommés par `quality-high`, en lecture seule. Le premier a vérifié l’identité stable malgré les automatisations homonymes, le rattrapage à travers une révision et le blocage après changement de génération. Le second a identifié puis revérifié l’invalidation appliquée aux minuteries et aux conditions, y compris si aucun déclencheur n’était encore rattaché. Les deux P1 reproduits sont corrigés. Le contre-audit maintient le verdict partiel pour les limites de contrat et l’intervalle entre l’acquittement du fait et l’écriture du planificateur.

La recette Core a également révélé qu’un recalcul exécuté immédiatement et sans écriture pouvait laisser une tâche terminée marquée comme active. Le correctif fait démarrer le travail après son enregistrement. Un test de régression couvre ce chemin sur chacun des deux environnements Core.

Pour relancer les vérifications, exécuter `python -m unittest discover -s tests -q`. Avec Python 3.14 et l’environnement Core correspondant, ajouter la racine du dépôt à `PYTHONPATH`, puis exécuter `python tests/qualify_advanced_scheduler.py -v`. L’essai navigateur utilise `python tests/real_advanced_automation.py --captures <dossier>` dans le même environnement, avec Chromium Playwright et le frontend associé à cette version de Core.

### Captures de l’éditeur natif

Chaque profil de recette part d’une instance 0.5.2-beta.3 avec une automatisation d’arrêt volontaire existante. Sa configuration a été comparée après mise à niveau et son action s’est exécutée sur le candidat.

| Cas | Core 2026.10.0 · frontend 20260930.2 | Core 2026.11.2 · frontend 20261028.6 |
| --- | --- | --- |
| Chauffage 30 minutes avant la cible du réveil choisi par son nom | [Capture](recette-02/2026.10.0/chauffage.png) | [Capture](recette-02/2026.11.2/chauffage.png) |
| Éclairage 10 minutes avant le premier son | [Capture](recette-02/2026.10.0/eclairage.png) | [Capture](recette-02/2026.11.2/eclairage.png) |
| Action 4 secondes après arrêt volontaire | [Capture](recette-02/2026.10.0/arret.png) | [Capture](recette-02/2026.11.2/arret.png) |
| Aucun réveil dans les huit prochaines heures | [Capture](recette-02/2026.10.0/condition.png) | [Capture](recette-02/2026.11.2/condition.png) |
| Règle d’arrêt volontaire héritée de 0.5.2-beta.3 | [Capture](recette-02/2026.10.0/historique.png) | [Capture](recette-02/2026.11.2/historique.png) |

## Recette physique courte

1. Sur une instance de recette, conserver une automatisation 0.5.2-beta.3 et vérifier son type et ses filtres après installation du candidat local.
2. Partager la prévision d’une catégorie depuis l’APK qualifié. Configurer un chauffage virtuel 30 minutes avant la cible et un éclairage virtuel 10 minutes avant le premier son. Laisser le téléphone en veille et vérifier les heures dans les traces HA.
3. Configurer un arrêt volontaire différé, puis vérifier un arrêt et deux reports successifs. Retirer le partage pendant une attente et vérifier l’absence d’action.
4. Tester une condition négative à huit heures sur une catégorie explicitement partagée avec une projection assez ancienne, puis la retirer ou réduire sa couverture. Vérifier que la condition devient fausse.
5. Redémarrer HA avant une échéance, puis après une échéance connue avec et sans rattrapage. Vérifier que deux automatisations homonymes restent indépendantes.

La préparation de 0.5.3-beta.1 dépend du traitement ou de l’acceptation explicite des limites ci-dessus. La livraison reste locale. La consolidation, la sauvegarde GitHub, la CI puis la publication conditionnelle relèvent d’une autorisation de livraison distincte.
