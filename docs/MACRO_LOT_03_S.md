# Horéveil · Lot 03.S · Stabilisation physique Home Assistant

## Périmètre et références

La branche locale `codex/03-s-stabilisation-physique` part de la préversion Home Assistant 0.5.4-beta.1, commit `cdb424c70c494f2d8d32326771177fb37ed71664`. La référence stable `main` est `c7fb6a2abe2e7d841e2fc0f0a5bed8a3e7ea0154`. La version de livraison envisagée après validation et autorisation distincte est 0.5.4-beta.2.

L’analyse Android en lecture seule porte sur `main` à `b8811980a9dc14eff259b7e4d79e083eca6c4209` et sur le candidat qualifié `c844d942e756d1682a2628722a9f8a99c5ff1794`. APK 2.7.4 build 2, révision embarquée `1abdf301500e`, Room 22.

## Bilan de la recette physique du macro-lot 03

L’utilisateur a confirmé la mise à jour par HACS, la conservation de l’association et des entités et la vérification des sept entités de diagnostic. Le calendrier signé et les prévisions v2 ont été acceptés, avec des prévisions valides. L’événement `alarm_reminder` a été reçu, publié et accepté. Le déclencheur `before_target` a été remis à l’heure prévue. Le téléchargement puis l’effacement du journal ont fonctionné. Le calendrier, l’association et les prévisions ont été conservés après effacement. Aucun effet manifeste sur la batterie Android n’a été observé.

L’extrait de trace montre le déclenchement. L’utilisateur a confirmé l’exécution finale des actions, dont le détail n’était pas visible dans l’extrait. Le présent rapport reprend ces observations sous forme de synthèse.

## 03.A01 · Sélecteur des réveils

Dans la version publiée, `_forecast_choices()` construisait les options de réveil exclusivement à partir de `snapshot.occurrences`. `_advanced_fields()` transmettait ces options aux déclencheurs horaires et aux conditions. La reproduction à partir d’un catalogue et d’une prévision synthétiques montre que le réveil actif apparaît, tandis que les identifiants autorisés sans occurrence sont absents.

Android produit déjà le catalogue événementiel signé depuis les réveils V2 filtrés par consentement individuel ou de catégorie. Il inclut les réveils autorisés, même lorsque le réveil, sa catégorie, le mode ou une absence empêchent une sonnerie, ou si la date est hors horizon. Home Assistant enrichit les sélecteurs de prévision avec les entrées de ce catalogue pour la même installation et le même flux, uniquement dans les catégories couvertes par la publication de prévision. La v2 déclare explicitement la source sans catégorie. Une couverture dont la borne basse reste inconnue peut autoriser un choix, tout en étant insuffisante pour établir une absence d’occurrence sur toute la fenêtre.

Les occurrences issues de la prévision signée gardent leur admissibilité propre et leur libellé lorsqu’il est partagé. En l’absence de ce libellé, le catalogue peut fournir le nom si les deux partages l’autorisent et que le rattachement correspond. Chaque retrait prend effet à l’application du remplacement signé du flux concerné. Après une suppression, un réveil peut encore figurer dans une occurrence de la dernière prévision, jusqu’à son remplacement ou son expiration. Les options gardent le format `flux/objet`, les alias, les libellés FR/EN et la désambiguïsation des homonymes. Une référence enregistrée, devenue indisponible, reste éditable sous le libellé « Indisponible » et ne revient pas à « Tous ».

Les données Android existantes suffisent pour le couple qualifié lorsque les partages catalogue et prévisions couvrent le réveil. Android autorise aussi les prévisions seules. Sans un catalogue événementiel qui autorise le réveil, une prévision sans ligne ne contient ni son UUID ni son rattachement. Elle ne permet donc pas de proposer ce réveil. La v1 des états ne déclare pas de source sans catégorie, ce qui empêche ce complément sans ligne directe en v1. Le catalogue du calendrier v1 dépend d’une autre autorisation et porte le nom de la catégorie, sans son UUID. Il ne permet pas une jointure sûre avec les périmètres des prévisions. [Contrat du catalogue événementiel](CATALOGUE_EVENEMENTS_V1.md) · [Contrat des états](ETATS_HOME_ASSISTANT_V1.md) · [Contrat du calendrier](CALENDAR_SNAPSHOT_SCHEMA_V1.md)

## 03.A02 · Conditions et autres sélecteurs

Les quatre déclencheurs temporels et les deux conditions partagent les mêmes choix de prévision. Les catégories viennent de l’état signé. Les modes explicitement autorisés par le catalogue dans le périmètre de la prévision ou fournis par la configuration signée gardent leur sélection. Les déclencheurs basés sur des faits gardent leurs sélecteurs propres, alimentés par le catalogue événementiel.

Une prévision courante et vide permet de configurer les types horaires et les conditions. La condition positive requiert une occurrence correspondante. La condition négative conserve les vérifications de validité et de couverture de toute la fenêtre. Elle exige également que le réveil ou le mode explicitement référencé soit encore identifiable dans ce périmètre. Avant correction, une référence de réveil disparue pouvait faire passer la condition négative sur une prévision couvrant sa catégorie. La couverture globale et les bornes temporelles suivent les règles existantes.

## 03.A03 · Remises et journal

Pour une échéance de prévision, `handed_off` est écrit après l’appel à `async_run_hass_job`. La revendication de l’occurrence est enregistrée avant cet appel. La clé de déduplication inclut la règle, l’installation et l’identité nominale de l’occurrence. Le journal regroupe sur cinq minutes les lignes dont les champs sont identiques, sans identité de règle ni d’occurrence. Le compteur `count` donne le nombre d’observations ainsi regroupées. Le champ `generation` correspond à la génération de consentement de la prévision v2. Le champ `reference` de `before_target` désigne la cible, en secondes Unix.

Dans la recette du 8 décembre 2026 à Paris, la référence indiquée correspond à la cible de 11 h 21, et le décalage de 60 s donne une remise à 11 h 20. Sur le banc, une règle donne une remise et deux automatisations distinctes à filtres et échéance identiques donnent deux remises regroupées sous `count=2`. Le détachement et la réinscription d’une même automatisation, l’injection d’une nouvelle projection v2 à révision supérieure avant échéance, puis le recalcul pour l’occurrence suivante ont été rejoués séparément à horloge contrôlée. Chaque scénario avec une seule règle conserve une seule remise de l’occurrence. Une remise planifie l’appel Home Assistant. La trace d’exécution reste la source pour vérifier le résultat des actions.

La ligne agrégée de la recette physique ne permet pas d’identifier les abonnements associés aux deux observations. Deux occurrences distinctes à la même cible peuvent aussi produire `count=2` pour une règle portant sur tous les réveils. Ce cas a été reproduit. Les vérifications n’ont pas mis en évidence de duplication lors des rechargements ou du recalcul. Le planificateur et le format du journal gardent leur comportement.

## Qualification locale

| Vérification | Core 2026.10.0 | Core 2026.12.0 |
| --- | --- | --- |
| Planificateur, sélecteurs et conditions à horloge contrôlée | 16 tests réussis | 16 tests réussis |
| Projections v2, reprise, borne horaire et charge | 14 tests réussis | 14 tests réussis |
| Réception signée, éditeur natif et actions Home Assistant | Réussi, frontend 20260930.2 | Réussi, frontend 20261125.4 |

Sur les deux versions de Core, l’éditeur a enregistré l’identifiant du réveil désactivé dans une condition avec une prévision v2 vide. Le banc a vérifié l’action de cette condition, la conservation de l’action différée à partir d’une preuve v2 signée et le repli v1.

La suite Python du dépôt a réussi ses 115 tests sur Python 3.14.10. Les vérifications locales hassfest, actionlint, Gitleaks sur les modifications et `git diff --check` ont réussi.

Pour rejouer les vérifications, lancer `python -m unittest discover -s tests -q`. Avec Python 3.14, le Core exact et la racine du dépôt dans `PYTHONPATH`, exécuter `python tests/qualify_advanced_scheduler.py -q`, `python tests/qualify_forecast_targets.py -q`, puis `python tests/real_forecast_targets.py` avec le frontend correspondant et Chromium Playwright. Le banc natif utilise un profil temporaire, une adresse de bouclage et des données synthétiques.

## Audit indépendant et verdict

L’audit `quality-high` en lecture seule n’a établi aucun P1 ni P2. Un cycle correctif a résolu ses deux P3. Les injections de remplacement vérifient désormais des révisions croissantes et le libellé d’une occurrence signée reste prioritaire sur celui du catalogue. Le contre-audit a conclu PASS, avec zéro constat ouvert dans le périmètre et un cycle utilisé sur les deux autorisés.

**Verdict du lot 03.S · PASS avec réserves.** Le catalogue et les prévisions doivent couvrir le réveil pour proposer son identité en l’absence d’occurrence. La ligne agrégée du journal physique ne permet pas de retrouver les deux observations d’origine. La livraison de 0.5.4-beta.2 est recommandée après validation du rapport et autorisation distincte, avec la recette physique minimale ci-dessous.

## Recette physique minimale après publication autorisée

1. Sur une instance de recette, vérifier l’association puis attendre l’acquittement du catalogue et d’une prévision v2 valides. Dans une catégorie partagée, préparer un réveil de test désactivé et garder un deuxième réveil distinct.
2. Créer une règle à action observable « Avant l’heure cible prévue du réveil » pour le réveil désactivé, avec 60 s d’avance. Vérifier qu’il apparaît également dans les conditions positive et négative. Vérifier sur une fenêtre connue et complète que la règle reste inactive, que la condition positive échoue et que la condition négative réussit.
3. Activer le réveil dans Android, attendre la nouvelle prévision et garder la même automatisation. Contrôler une remise unique et l’action à l’heure attendue dans la trace. Recharger la règle une fois avant l’échéance si l’on veut rejouer la vérification de déduplication.
4. Retirer les partages qui autorisent l’identité du réveil pour ce sélecteur. Après confirmation des remplacements, vérifier la disparition du choix pour une nouvelle règle, l’affichage « Indisponible » dans la règle existante et l’absence d’action élargie. Si un autre partage autorise toujours une occurrence, vérifier que ce choix reste légitimement disponible dans ce périmètre.
