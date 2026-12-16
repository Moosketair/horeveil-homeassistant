# 05.A — Données des cartes Horéveil

La carte lit un capteur HA par flux d’installation et par entrée d’intégration. Le rôle du capteur est de projeter, en mémoire, une révision déjà validée de l’état signé. Le même identifiant de réveil sur deux téléphones reste deux sources distinctes.

| Information | Directement disponible | Calcul fiable ou limite |
| --- | --- | --- |
| Téléphone et installation | Le registre HA rattache le flux à un appareil. Le nom partagé est facultatif. | La carte conserve la sélection par identifiant d’entité. La réception récente ne renseigne pas sur la présence réseau. |
| Réveils | Le catalogue négocié peut fournir identifiants, libellés, catégories et modes affectés. Dans les prévisions, l’identifiant du réveil appartient à celui de l’occurrence. | 05.A propose les réveils représentés dans la projection. Une absence de ligne ne prouve aucune désactivation. |
| Catégories | Identifiant et libellé facultatif par catégorie dans l’état signé. Une occurrence peut être sans catégorie. | Aucune couleur métier dans ce contrat. |
| Activation et modes | La configuration partagée donne l’activation de la catégorie, le filtrage des modes et le mode sélectionné. | Le nom du mode actif exige une catégorie activée, le filtrage actif, un mode sélectionné et son libellé partagé. L’activation individuelle du réveil reste inconnue. |
| Cible et premier son | Chaque occurrence d’état signé donne les deux instants UTC. Le calendrier historique v1 admet une cible omise égale au premier son. | La différence donne l’avance prévue en secondes. Une avance positive établit un début anticipé. Le type exact de sonnerie et le comportement physique restent inconnus. |
| Décompte, date relative | La carte dispose de la cible et de l’horloge du navigateur. | Différence des instants absolus pour le décompte. Format de présentation selon les préférences HA. |
| Rappels | Un événement réel `alarm_reminder` peut signaler un rappel survenu. | L’état signé ne donne pas une heure de rappel future. |
| Événements réels | Les événements négociés peuvent annoncer démarrage, démarrage progressif, rappel, arrêt ou report. Les états d’exécution expirent selon le TTL du contrat. | Un événement passé ne prédit pas la prochaine occurrence. Aucune jointure entre un événement et une prévision dans 05.A. |
| Révision, consentement et synchronisation | L’état signé porte révision, génération, date de génération. Le récepteur conserve la date de réception. | Le capteur expose les deux dates lorsque la prévision est valide. Le récepteur reste responsable des révisions et retraits. |
| Couverture | Le schéma d’état v2 déclare les sources et leur borne inférieure de complétude, éventuellement inconnue. La validité de la révision expire à forecast_until. La fenêtre se termine à forecast_end (exclu), et le premier son détermine l’appartenance à cette fenêtre. | Une absence exige une fenêtre encore valide et la preuve de complétude pour toutes les sources consultées. Une liste vide du schéma d’état v1 ne suffit pas dans cette carte. |
| Retrait ou indisponibilité | Le diagnostic distingue un partage désactivé explicitement, un futur début de validité, une couverture inconnue et une expiration. Une source désactivée ou inaccessible dans HA peut disparaître. | Un retrait explicite observable donne `not_shared`. Après disparition de l’entité, le seul diagnostic possible pour la carte est l’indisponibilité. |

## Origine et parcours

Le calendrier historique est décrit dans [le contrat v1](CALENDAR_SNAPSHOT_SCHEMA_V1.md). Il organise les événements autour du premier son et son mode décrit une affectation. Les capteurs natifs existants donnent une prochaine valeur par catégorie, et les calendriers ne transportent pas l’intégralité des champs de filtrage et de couverture. Le capteur `card_forecast` exposé dans 05.A utilise le décodeur d’état signé, `StateProjection`, le registre d’entités et le signal de mise à jour existants. La découverte utilise l’attribut numérique `horeveil_card_schema`. Le capteur peut être désactivé par l’administrateur HA. L’accès en lecture au capteur accorde la lecture de la projection partagée du téléphone entier.

Le corps projeté est mis en cache en mémoire pour la durée d’une révision. Ses champs sont exclus de Recorder. Le champ `occurrences` ne contient que les lignes du snapshot de ce flux. Une nouvelle révision remplace la précédente. Les états non valides ne fournissent que le marqueur de schéma. Les références techniques aux cibles déplacées, annulées ou passées restent internes au moteur. La vue ne conserve ni configuration du téléphone ni historique privé côté navigateur. Les filtres mémorisés dans la configuration de la carte utilisent les identifiants.

## Vérification ciblée

Les deux environnements réutilisés de Core, 2026.10.0 et 2026.12.0, ont chacun passé les deux tests de `tests/qualify_card_forecast.py` et les quatorze tests de `tests/qualify_forecast_targets.py`. Les vecteurs couvrent les projections v1/v2, la couverture vide complète, les instants avant validité et à expiration, le retrait et la lecture d’une source manquante alors qu’une autre transmet. La suite existante vérifie également le traitement des références et la planification à volume élevé. Ce dernier contrôle mesure le moteur existant, pas le transport navigateur d’un capteur maximal.

## Extension 05.B — Réveils sans occurrence connue

Le champ facultatif `alarms` complète la projection valide avec les réveils du catalogue signé. Un tableau vide signifie que le catalogue applicable ne fournit aucun réveil dans le périmètre de la prévision. La valeur `null` signifie que le catalogue est absent ou incompatible. Les cartes conservent alors les réveils explicitement présents dans les occurrences autorisées.

La jointure utilise la même entrée HA, le même flux, la même installation et une catégorie autorisée par la prévision. En v2, la déclaration de couverture identifie les catégories partagées, y compris les réveils sans catégorie lorsque cette source est explicitement déclarée. En v1, seules les catégories identifiées dans le snapshot autorisent une jointure. Le nom du catalogue exige à la fois le partage de noms du catalogue et celui des libellés de l’état. Le protocole suit indépendamment les révisions et générations des deux flux.

Le signal d’une révision ou d’un retrait du catalogue actualise les attributs du capteur, même lorsque la révision de la prévision reste identique. Un état expiré ou non partagé omet les lignes et les noms. Recorder exclut `alarms` avec les autres métadonnées privées. Aucun champ de cette projection ne renseigne l’activation individuelle du réveil.
