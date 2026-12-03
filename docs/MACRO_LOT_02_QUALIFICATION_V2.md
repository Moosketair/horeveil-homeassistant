# Horéveil · Macro-lot 02 · Qualification commune du contrat v2

**Terminé pour la préparation locale de 0.5.3-beta.1.** Les deux limites du premier volet sont résolues avec le contrat v2. La recette physique sur Galaxy S25+ reste ouverte avant livraison conjointe.

## Références de recette

| Composant | Référence |
| --- | --- |
| Home Assistant | Branche `codex/0.5.3-declencheurs-avances`, code qualifié `b128aafb87275e1b7dc37d84cb7c487252e55202`, issu de `5eab071fb9d076613dc868682bc3c08797c6f33a`. |
| Dernière préversion publique de référence | 0.5.2-beta.3, `49633bd44beedafb9bd72e14d4544c653829b03b`. |
| Android | Branche `codex/02-contrat-previsions`, passation `3cfe6f0b23e1e10b8c5f1242fb3fe06a23ec8a2d`. |
| APK testé | Debug 2.7.4 build 2, Room 22, révision embarquée `7ed2d24d4540`, SHA-256 `294CF219D319175A6729D488E117897977B7AEDC7B1174C73CEBA4134079DCBC`. |
| APK antérieur 01.S | Debug 2.7.4 build 2, Room 22, révision `4c2087459586`, SHA-256 `3C425F739833163E5056855AC58D3D9578EFC406768CFAE436C224F894E9351E`. |
| Vecteurs Android | 13 corps signables reproduits à l’identique, SHA-256 du blob Git `53C7D51D282B183D0A0FA89C242C5273526323E0E5BFBC68F3F7A4207554EEA3`. [Fixture](../tests/fixtures/forecast-targets.json) |

## Résolution des deux limites du lot

**Après l’heure cible.** Une référence signée `pending` ou `passed` maintient une échéance déjà armée pour la même occurrence, la même catégorie et la même cible UTC. L’arrêt anticipé d’un crescendo et le report peuvent conserver cette cible. Les états `cancelled`, `ineligible`, `undetermined`, la disparition de la preuve et l’expiration neutralisent le différé. Un déplacement retire l’ancienne cible et une ligne future peut armer le nouvel horaire. La déduplication garde l’identité nominale par automatisation. Si le déplacement arrive pendant l’écriture de la revendication, l’action obsolète est écartée et la revendication sans appel est libérée avant le recalcul. Une cible reste une prévision, y compris au statut `passed`.

**Absence de réveil.** La condition exige une preuve signée couvrant toute la fenêtre en heure cible. Chaque source applicable doit avoir une borne basse atteinte et une borne haute au-delà de la fin incluse demandée. Une liste complète et vide est probante. Une source absente, périmée ou partielle laisse la condition fausse. Un choix global requiert une projection probante pour chaque téléphone autorisé concerné, y compris si un de ces téléphones n’a encore rien envoyé. La source « Sans catégorie » est incluse quand elle est partagée et couverte. Le mode, quand il est filtré, doit être établi par la configuration partagée. La condition positive s’appuie sur les occurrences futures visibles.

## Protocole, reprise et coût

Le statut HTTPS signé annonce `Horeveil-States-Forecast-Targets: 1` quand l’association dispose d’une route d’états chargée et que le registre est lisible. Le nouvel APK émet v2 après négociation et conserve v1 avec un serveur ancien ou si le corps complet dépasserait la limite de taille. Le récepteur valide les deux formats sur la même route et dans le même ordre de révisions. Le digest reste le SHA-256 des octets soumis à la signature. Le Store restaure le format reçu. Les calendriers, le catalogue, les événements réels et les identifiants des automatisations gardent leur format.

Une époque locale inscrite dans le garde durable des états interdit de rattacher une ancienne preuve après un repli v1, une projection indisponible ou un changement de génération. Le contrôle final avant appel vérifie l’époque et la catégorie courantes. Une référence ne porte aucune preuve d’un déclenchement réel. Les filtres liés à l’heure de l’armement restent applicables à une référence autorisée si le mode change après un passage confirmé. Un retrait de la configuration partagée et un retrait de la catégorie peuvent rendre la preuve inapplicable.

Le planificateur garde un seul timer par entrée. Le Store atteste les armements des règles indépendamment. Les mêmes paires horaires sont stockées une seule fois dans la table de preuves. La conservation maximale des preuves est de 48 heures et une seconde après la cible. Une interruption entre l’écriture de la revendication et l’appel peut perdre l’exécution. Une interruption entre l’acquittement d’un saut ou d’un report et l’écriture du marqueur évènementiel peut retarder l’invalidation locale jusqu’à l’état suivant. L’écart d’horloge et l’expiration des projections gardent leurs bornes.

## Résultats

### Compatibilité des couples

| Couple | Vérification |
| --- | --- |
| Android 01.S et HA 0.5.2-beta.3 | Preuve de passation Android sur Core 2026.11.2 et API 37. Association signée et projection v1 initiale reçue. |
| Android 02 et HA 0.5.2-beta.3 | Preuve de passation sur Core 2026.11.2 et API 26. 18 publications v1 et 18 étapes sur le premier candidat Android. Le Debug final a confirmé la publication v1 initiale. |
| Android 01.S et HA avec contrat v2 | Rejoué sur API 37 et Core 2026.11.2 avec l’APK archivé. Le serveur annonce la capacité et reçoit les projections v1 signées. |
| Android 02 et HA avec contrat v2 | Debug final sur API 26 avec Core 2026.10.0 et sur API 37 avec Core 2026.11.2. Le banc API 26 a terminé les 18 étapes avec 17 publications v2 acceptées, une réponse perdue puis rapprochée par son digest et le retrait complet final. Les deux récepteurs ont reçu des références signées de déplacement, d’annulation et de passage. Après un report et l’arrêt de la sonnerie de reprise, la ligne future était absente et l’action Home Assistant s’est exécutée. Le banc API 26 a vérifié l’échéance de deux minutes avec le timer natif. Le banc API 37 a vérifié celle de quatre minutes avec horloge contrôlée. |

Sur API 37, le rechargement de l’intégration a conservé la projection. Le dernier retrait a été reçu en génération 2 avec une liste de références vide. Le banc s’est arrêté sur son assertion de transport qui exigeait que le retrait soit encore en attente au moment de rouvrir le tunnel ADB. Ce chemin de retrait est allé jusqu’à la désactivation complète sur API 26. Les tests à horloge contrôlée vérifient séparément qu’un retrait sur une échéance encore en attente bloque l’action.

### Tests et audit

| Vérification | Résultat |
| --- | --- |
| Non-régression Python | 111 tests réussis. |
| Automatisations à horloge contrôlée | 12 scénarios historiques et 14 tests ciblés v2 réussis sur Core 2026.10.0 et 2026.11.2. Les 14 tests utilisent les 13 vecteurs Android et vérifient les bornes, le repli v1, la reprise, la déduplication et la couverture. |
| Réception et éditeur natifs | Réussite sur Core 2026.10.0 avec frontend 20260930.2 et Core 2026.11.2 avec frontend 20261028.6. Corps synthétiques signés sur HTTPS réel, digest et doublon contrôlés. L’action après cible s’exécute après réception de `passed` avec la liste vide. La condition à huit heures permet l’action attendue. Le repli v1 est accepté sur le flux existant. |
| Charge globale, Store simulé, Core 2026.10.0 et 2026.11.2 | 18 000 occurrences, quatre téléphones, 120 règles globales, un timer, médiane 30,3 à 34,7 ms et 360 367 octets dans le banc de recette. Avec 120 règles filtrées par réveil, 2,6 à 4,0 ms et 33 917 octets. |
| Contre-mesure indépendante | Sur des corps strictement décodés et la même charge globale, médiane 25,9 à 30,2 ms et 282 967 octets sans rattrapage. Avec une tolérance de 30 minutes, médiane 98,1 à 101,4 ms et 1 826 685 octets. Les mesures excluent le disque. |

**Audit indépendant favorable.** L’unique cycle supplémentaire `quality-high` a été consommé. Les régressions reproduites pendant l’audit ont porté sur la barrière durable lors du repli v1, le mode d’armement, un déplacement concurrent à la déduplication, la non-divulgation d’une catégorie retirée et le coût des règles globales. Le contre-audit a vérifié la sérialisation compacte, la restauration exacte et le refus d’une référence de Store vers un autre flux. Aucun P1 ou P2 ne reste ouvert dans le périmètre audité.

Pour reproduire les tests, lancer `python -m unittest discover -s tests -q`. Avec Python 3.14 et le Core ciblé, ajouter la racine du dépôt à `PYTHONPATH`, puis lancer `python tests/qualify_advanced_scheduler.py -q`, `python tests/qualify_forecast_targets.py -q` et `python tests/real_forecast_targets.py --captures <dossier>` dans l’environnement Core doté de Chromium Playwright.

Le banc AVD réutilise l’instrumentation Android existante et le vrai décodeur HA. Les adaptations locales `.venv/macro02-final/android-core.py` et `.venv/macro02-final/recipe_state_projection.py` copient le composant HA dans un profil temporaire. Elles enregistrent des observations expurgées sous `.venv/macro02-final/native-api26`, `.venv/macro02-final/final-api37` et `.venv/macro02-final/legacy-api37`. Les preuves historiques des deux anciens couples restent dans la passation Android.

### Captures

| Parcours | 2026.10.0 | 2026.11.2 |
| --- | --- | --- |
| Action quatre minutes après la cible du réveil choisi par son nom | [Capture](recette-02/v2/2026.10.0/continuite_v2.png) | [Capture](recette-02/v2/2026.11.2/continuite_v2.png) |
| Condition d’absence à huit heures | [Capture](recette-02/v2/2026.10.0/absence_v2.png) | [Capture](recette-02/v2/2026.11.2/absence_v2.png) |

### Recette physique courte

1. Sur le Galaxy S25+, vérifier la révision `7ed2d24d4540` dans **Fiabilité et autorisations**. Utiliser une instance HA de recette et les partages voulus.
2. Armer une action virtuelle après l’heure cible, puis vérifier un passage normal, un arrêt anticipé du crescendo, une annulation et un déplacement avant la cible. Rejouer après un redémarrage de HA et après retrait du partage.
3. Sélectionner une catégorie vide et complète, puis « Sans catégorie » partagé. Vérifier la condition négative à huit heures. Rejouer avec un périmètre incomplet ou une projection expirée.
4. Rejouer une règle créée en 0.5.2-beta.3 et vérifier que l’APK en veille continue de fournir les échéances déjà reçues par HA.

La recette Galaxy S25+ de cette combinaison reste à effectuer. La qualification physique du lot 01.S et les 531 tests JVM reposent sur les preuves de passation Android.

### Livraison

La livraison reste locale. Après validation du rapport et autorisation, appliquer une intervention autonome par dépôt pour enchaîner consolidation, sauvegarde GitHub, CI et publication conditionnelle. La livraison conjointe doit tenir compte de la recette physique.
