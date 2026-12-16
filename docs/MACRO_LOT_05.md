# Macro-lot 05 — Finalisation Lovelace Horéveil

Point de départ validé par le pilote : `346bd30374c5`, branche locale `codex/05-a-lovelace`. Ce rapport clôt la qualification de 05.B+C+D et intègre la correction de la réserve beta.2. [Cadrage technique 05.A](MACRO_LOT_05_A.md) · [Direction graphique validée](MACRO_LOT_05_AR.md)

## Quatre cartes, un seul composant HACS

| Carte | Comportement livré |
| --- | --- |
| Prochain réveil | Les trois formats et options 05.A.R conservent le rendu validé. La vérification locale de fraîcheur s’applique aussi aux libellés de son éditeur. |
| Mes réveils · 05.B | Réveils autorisés, triés par prochaine cible connue. Un réveil issu du catalogue peut figurer sans occurrence. La carte distingue absence sur la période couverte, prochaine occurrence inconnue et activation individuelle inconnue. |
| Planning Horéveil · 05.C | Cibles futures explicites triées par date, puis heure et identifiant. Le premier son peut apparaître en complément, avec sa date s’il précède le jour cible. L’horizon sélectionne 1, 3, 7, 14 ou 30 jours civils. Une journée vide couverte se distingue d’une couverture partielle et d’une date hors fenêtre. |
| Synthèse Horéveil · 05.D | Nombre d’occurrences restantes aujourd’hui, demain ou sur sept jours. La carte indique un nombre complet quand la période est couverte. En couverture partielle, elle affiche le nombre connu s’il est positif. La dernière réception et les bornes de validité restent configurables. |

Les trois éditeurs utilisent les composants Home Assistant, des libellés FR/EN, le même modèle de choix du téléphone, des filtres par catégorie et réveil, et les options de titre, d’icône et d’informations visibles. Ils enregistrent une configuration Lovelace compatible YAML. Un filtre attaché à un téléphone ne peut pas migrer sur une autre installation.

Un seul capteur par flux fournit la projection. Il joint le catalogue courant au même couple installation et flux, dans les catégories autorisées par la prévision. Un libellé de catalogue demande les deux autorisations pertinentes. Les occurrences du partage d’état gardent leur propre autorité. Une révision catalogue actualise immédiatement le capteur et une révocation retire les données concernées. L’attribut `alarms` rejoint les attributs privés exclus de Recorder. Une réception indique la fraîcheur d’un instantané. Le statut de connexion du téléphone demeure inconnu. [Matrice des données](05A_DONNEES.md)

Les cartes utilisent l’heure cible pour les jours et les compteurs. Un premier son à 23 h 55 et une cible à 0 h 05 appartiennent au lendemain. Le moteur de couverture traite les fenêtres comme des intervalles à borne supérieure exclue. Une cible explicitement transmise au-delà de la borne reste une occurrence connue sans preuve de complétude pour cette journée. Les catégories observées dans les occurrences sont vérifiées avant filtrage. Si le catalogue situe un réveil dans une ancienne catégorie, cette référence ne suffit pas à prouver son absence dans la sélection. Les options de l’éditeur se rafraîchissent aux bornes locales de validité et au retour au premier plan.

## Condition d’absence beta.2

La condition sur un téléphone pouvait valider séparément un réveil et un mode précis issus de deux catégories différentes. Elle interprétait alors leur intersection vide comme une absence prouvée. Le moteur exige maintenant une catégorie compatible commune entre les deux références. Les quatre variantes de régression couvrent un réveil avec ou sans occurrence et un mode présent dans l’état ou uniquement dans le catalogue. Le contrôle positif avec un mode compatible reste couvert. Le correctif est isolé dans `163d592`. [Règles des conditions](DECLENCHEURS_AVANCES.md)

## Contre-audit indépendant

**PASS ciblé sur le périmètre relu et rejoué**, après correction des contre-exemples. Il a reproduit la cible franchissant minuit, la catégorie devenue incompatible, le saut d’horloge après expiration, la conservation de libellés dans l’éditeur et les champs YAML superflus. Le rejeu final a vérifié la cible à 0 h 05, les journées de 23 h et 25 h, la disparition des libellés à expiration, la reprise sur la même entité après correction de l’horloge et la libération des écouteurs et minuteries au démontage. La revue a aussi vérifié le périmètre des révisions catalogue, l’exclusion Recorder et le renouvellement des URL des cinq modules JavaScript. Les résultats Core, SQLite et HACS proviennent des bancs de la mission.

## Qualification des cartes et du transport

| Vérification | Résultat |
| --- | --- |
| Frontend | 15 tests Node réussis. Filtres, homonymes, égalités, dates locales, changements d’heure, limites de couverture, reconnexion, éditeur et expiration locale. |
| Python | 115 tests portables réussis. Sur chacun des Core, 3 tests de projection, 14 tests des cibles et 18 tests du planificateur réussis. |
| Core 2026.10.0, frontend 20260930.2 | PASS navigateur en français pour les quatre cartes et les trois nouveaux éditeurs, zéro erreur JavaScript dans le rejeu final. PASS de la non-régression des trois formats et de l’éditeur de Prochain réveil. |
| Core 2026.12.0, frontend 20261125.4 | PASS navigateur en français et en anglais, zéro erreur JavaScript dans les rejeux finaux. PASS de la non-régression des trois formats et de l’éditeur de Prochain réveil. |
| État et transport signés | `real_state_projection.py` et `real_forecast_targets.py` PASS sur chaque Core. Réception signée, doublons, isolation, mode, heure, continuité v2, calendrier, sauvegarde de la condition native, redémarrage et révocation. |
| HACS 2.0.5 | PASS de la méthode d’extraction officielle sur archive locale, en installation neuve et en mise à jour par-dessus la beta.2. Les 48 fichiers du candidat correspondent aux sources. Les quatre cartes se chargent automatiquement dans les deux Core jetables par les URL versionnées. |
| Recorder | PASS sur les deux Core. La requête SQLite retrouve les états du capteur et confirme l’absence des clés privées, dont `alarms`, dans les lignes contrôlées. |

Le banc vérifie Sections et Masonry en clair et sombre, à 390, 900 et 1360 px. Il couvre la sauvegarde et la réouverture des éditeurs, l’aperçu en cours d’édition, deux téléphones présentant des identifiants de catégories et de réveils communs, le retrait du réveil de catalogue sans occurrence, le filtrage, la couverture partielle, l’expiration, la coupure WebSocket, le retrait pendant la coupure, la reprise et le rechargement. Les essais utilisent les états synthétiques signés sur des profils en boucle locale. Les contrastes sont ceux de Home Assistant. La lecture physique à distance reste hors du banc.

La réserve native de Core 2026.10.0 acceptée pour la coupure complète reste documentée dans le rapport 05.A.R. Dans un premier essai, le rechargement immédiat a également affiché temporairement « Erreur de configuration » sur le tableau de bord. Le rejeu final contrôlé passe. Sous Core 2026.12.0, un essai a coupé le WebSocket pendant `config/device_registry/list` et a reproduit un rejet natif `Connection lost` (code 3). Le banc final termine le rafraîchissement du registre avant de déclencher la coupure et garde son assertion sur toutes les erreurs JavaScript. Les modules Horéveil lisent les états transmis par Lovelace.

### Preuves graphiques

- Les quatre cartes montées dans Lovelace sous Core 2026.12.0. [Thème clair](C:/Users/moosk/Documents/Codex/artefacts-projets/horeveil-homeassistant/captures/05-qualification/quatre-cartes-clair.png) · [Thème sombre](C:/Users/moosk/Documents/Codex/artefacts-projets/horeveil-homeassistant/captures/05-qualification/quatre-cartes-sombre.png)
- Les éditeurs et leurs aperçus. [Prochain réveil](C:/Users/moosk/Documents/Codex/artefacts-projets/horeveil-homeassistant/captures/05-qualification/2026.12.0-editeur.png) · [Mes réveils](C:/Users/moosk/Documents/Codex/artefacts-projets/horeveil-homeassistant/captures/05-qualification/2026.12.0-fr-horeveil-my-alarms-editeur.png) · [Planning](C:/Users/moosk/Documents/Codex/artefacts-projets/horeveil-homeassistant/captures/05-qualification/2026.12.0-fr-horeveil-planning-editeur.png) · [Synthèse](C:/Users/moosk/Documents/Codex/artefacts-projets/horeveil-homeassistant/captures/05-qualification/2026.12.0-fr-horeveil-summary-editeur.png)
- Les états particuliers. [Couverture partielle](C:/Users/moosk/Documents/Codex/artefacts-projets/horeveil-homeassistant/captures/05-qualification/2026.12.0-fr-couverture-partielle.png) · [Expiration](C:/Users/moosk/Documents/Codex/artefacts-projets/horeveil-homeassistant/captures/05-qualification/2026.12.0-fr-expiration.png) · [Indisponibilité](C:/Users/moosk/Documents/Codex/artefacts-projets/horeveil-homeassistant/captures/05-qualification/2026.12.0-fr-indisponible.png) · [Partage retiré](C:/Users/moosk/Documents/Codex/artefacts-projets/horeveil-homeassistant/captures/05-qualification/2026.12.0-fr-retrait.png)

### Rejeu

Exécuter `node --test tests/lovelace-model.test.mjs tests/lovelace-overviews.test.mjs`, puis `python -B -m unittest discover -s tests -q`. Avec Python 3.14 et chaque environnement Core, exécuter `qualify_card_forecast.py`, `qualify_forecast_targets.py` et `qualify_advanced_scheduler.py` via `unittest discover -s tests -p <fichier>`. Les bancs `real_lovelace.py` et `real_lovelace_overviews.py` prennent `--captures <dossier>`, le second accepte aussi `--language fr|en`. Le test HACS prend le ZIP officiel HACS 2.0.5 déjà présent en paramètre.

### Non-régression des automatisations historiques

Les bancs `real_advanced_automation.py` et `real_automation_ux.py --language fr --channel chrome` passent sur les deux Core. La migration vérifie les sélecteurs et actions natifs, la persistance des automatisations, la réception signée, la déduplication et une référence retirée. Le banc beta.1 vérifie désormais le chemin du module chargé. Un `PYTHONPATH` pointant sur le dépôt pouvait charger le code courant pendant la phase historique et faire attendre un ancien libellé absent. L’éditeur d’automatisation natif peut encore nécessiter une réouverture après un changement de catégorie pour demander à nouveau ses choix, limite déjà documentée.

## Clôture et livraison

**Verdict global soumis au pilote · PASS.** Les trois cartes et la correction obligatoire des conditions d’absence passent les portes de qualification. La réserve réseau native de Core 2026.10.0 déjà acceptée et les limites des scénarios navigateur restent consignées ci-dessus.

Les commits locaux sont `163d592` pour la condition d’absence, `528bc73` pour la projection catalogue, `2ebf708` pour les cartes et leurs éditeurs, puis `f05c5f2` pour le rattrapage d’horloge et la fraîcheur des libellés. Le commit de clôture porte le présent rapport et les bancs navigateur. Les modifications de `AGENTS.md` et `README.md` préexistaient à la mission et restent dans l’arbre de travail.

- Intégration. `advanced_automation.py`, `state_snapshot.py`, `state_entities.py`, `state_sensor.py`, `card_forecast.py`, `catalog_devices.py` et `lovelace.py`.
- Frontend. `frontend/editor.js`, `frontend/model.js`, `frontend/overview-model.js` et `frontend/horeveil-overviews.js`.
- Tests. `tests/lovelace-model.test.mjs`, `tests/lovelace-overviews.test.mjs`, `tests/qualify_advanced_scheduler.py`, `tests/qualify_card_forecast.py`, `tests/real_automation_ux.py`, `tests/real_lovelace.py` et `tests/real_lovelace_overviews.py`.
- Documentation. Le présent rapport, la matrice `05A_DONNEES.md` et les guides `DECLENCHEURS_AVANCES.md` et `ADVANCED_AUTOMATIONS.en.md`.

Les deux environnements Core, Chrome et Chromium Playwright ont été réutilisés. Les profils et certificats jetables ont été supprimés. Les 57 captures et planches conservées occupent environ 1,86 Mio. Le volume C: disposait de 414,59 Gio au départ et 414,58 Gio à la clôture, au-dessus du seuil de vigilance de 149 Gio.

**Recommandation HACS.** Après validation du pilote, livrer les quatre cartes ensemble depuis le dépôt d’intégration existant. L’extraction et le démarrage local confirment la faisabilité du parcours avec une seule installation. La future version pourra reprendre les contrôles d’archive, de redémarrage et de cache, puis vérifier le téléchargement depuis HACS et la recette sur une installation réelle avec l’autorisation du pilote.
