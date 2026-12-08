# Horéveil · Macro-lot 03 · Diagnostics Home Assistant et qualification commune

## Verdict

**Qualifié pour la préversion.** Le dernier cycle Android a levé les réserves du statut HTTP 403 et du retrait après redémarrage API 37 sur le récepteur Home Assistant exact `8974b2a6685f`. Le `main` Android livré à `b8811980a9dc14eff259b7e4d79e083eca6c4209` diffère du candidat `c844d942e756d1682a2628722a9f8a99c5ff1794` uniquement par trois fichiers de documentation. L’APK qualifié 2.7.4 build 2, Room 22, embarque `1abdf301500e` et son SHA-256 est `8424EDAB0DF7C57F927678E4104F26B6311CFB4FD6E3DED316559A795D8D9A87`. La recette Galaxy S25+ et l’observation de plus de 48 heures sont favorables pour Android. La recette physique du couple avec Home Assistant 0.5.4 reste à effectuer. [CI Android](https://github.com/Moosketair/horeveil-android/actions/runs/47947603766)

Les références et réserves ci-dessous décrivent la qualification Home Assistant initiale, avant le dernier cycle correctif Android.

| Référence | Valeur |
| --- | --- |
| Branche HA | `codex/03-diagnostics-fiabilite` |
| Commit HA de l’implémentation et des tests | `4139fef54e86788efa0e9d43eb0d106c4615bf6d` |
| Base de la branche HA | `4255bd895e70be23f5f89b0c731faaab36e9674e`, préversion publique `0.5.3-beta.1` |
| Main HA local | `c7fb6a2abe2e7d841e2fc0f0a5bed8a3e7ea0154` |
| Branche Android de passation | `codex/03-diagnostics-fiabilite` |
| Commit Android de passation | `f975366f94f89e79fec5640b7ce6cd54de1f92d1` |
| Révision Android embarquée | `c757a619b92189423299c7404467db674e760c64` |
| APK Android | `fr.moosketair.horeveil`, 2.7.4 build 2, SDK 26–37, Room 22, 19 561 197 octets |
| SHA-256 APK Android | `BD9EA536190662CF8BD004ECEA58133769F9B9619EB04A8AFD2402F64C67D3D9` |
| SHA-256 certificat Debug | `023d1d4d6504623984b0828e246fe9a22b1ba1edecbc23191364c9a060a3c43d` |
| SHA-256 APK de référence du lot 02 | `294CF219D319175A6729D488E117897977B7AEDC7B1174C73CEBA4134079DCBC` |

Les arbres de travail des deux dépôts étaient propres avant l’intervention. Les empreintes des APK ont été calculées sur les binaires existants et la signature du candidat a été vérifiée avec `apksigner`. Les rapports Android distinguent le commit de passation du code figurant dans le binaire. [Préversion publique de référence](https://github.com/Moosketair/horeveil-homeassistant/releases/tag/0.5.3-beta.1)

## Architecture

| Mécanisme existant | Observation réutilisée |
| --- | --- |
| Association directe et métadonnées | Authentification du statut, capacités et accès annoncés, dernière version Android reçue de `PhoneMetadataStore`. Les erreurs avant authentification restent à la portée de l’instance. |
| Calendrier global et webhook | Sélection de source, révision, résultat de réception et de persistance, heure de réception et expiration. |
| Catalogue, événements et états v1/v2 | Révision ou séquence, génération, résultat et type, retrait, doublon, expiration, version de schéma reçue et publication native effective. Les prévisions d’état utilisent la projection existante et son timer. |
| Déclencheurs avancés et conditions | Le moteur existant journalise armement, recalcul, annulation et remise. Les motifs documentés proviennent des décisions disponibles. Les conditions continuent à utiliser les bornes, la couverture et les consentements existants. |
| Persistance et déduplication | L’écriture fonctionnelle, la génération, l’acquittement et le curseur restent dans leurs propres stores. L’acquittement dans le journal prouve la production de la réponse côté HA. |
| Diagnostics natifs | Route de téléchargement de l’entrée protégée par Core et action d’effacement administrateur. Les rapports sont générés à la demande. |

Le journal reçoit des observations bornées en mémoire et les écrit en différé dans `.cache/horeveil.diagnostics.json`. Le fichier courant et la copie atomique sont plafonnés à 2,5 Mo chacun, avec au plus 4 096 lignes et sept jours glissants. Les répétitions identiques sont regroupées. Le nettoyage a son échéance interne à l’instance. L’ordonnanceur des réveils garde son unique timer de planification par entrée. Le journal fonctionne sans télémétrie, interrogation du téléphone ou nouveau contrat réseau.

Les entrées utilisent un alias par téléphone dans le rapport. Les observations déjà rattachées à une autre entrée restent isolées. Les rejets authentifiés sans destination figurent avec le téléphone si celui-ci appartient à l’entrée consultée. Les valeurs d’export proviennent de vocabulaires fermés, d’entiers bornés et d’une version d’application au format numérique. Les noms, secrets, URL, clés, signatures, digests du protocole et identifiants complets sont exclus. Recorder conserve sa politique propre.

### Entités

| Portée | Clé d’entité | Statut |
| --- | --- | --- |
| Entrée et calendrier global | `calendar_forecast_until` | Nouveau, Diagnostic |
| Entrée | `advanced_pending` | Nouveau, Diagnostic. Échéances armées du moteur, prévisions et événements en attente réellement actifs. |
| Téléphone avec projection d’état | `state_forecast_validity`, `state_forecast_until` | Nouveaux, Diagnostic |
| Entrée et calendrier global | `calendar_received_at`, `calendar_freshness` | Existants, catégorie Diagnostic et identifiants conservés |
| Téléphone avec projection d’état | `state_received_at` | Existant, catégorie Diagnostic et identifiant conservé |
| Entrée et catégories | Entités d’événement Horéveil | Existantes, dernier événement effectivement publié |

Les nouveaux identifiants uniques sont `{entry_id}_calendar_forecast_until`, `{entry_id}_advanced_pending`, `{entry_id}/state/{stream}/state_forecast_validity` et `{entry_id}/state/{stream}/state_forecast_until`.

Le téléchargement présente la dernière tentative, le dernier succès observé, les erreurs, les capacités et la dernière version Android par téléphone. Ces détails ne sont pas placés dans les attributs des entités. Le panneau Horéveil conserve la fiche du téléphone et sa version déclarée. [Guide des diagnostics et de l’effacement](GUIDE_DIAGNOSTICS.md) · [Guide en anglais](DIAGNOSTICS.en.md)

Les captures ont été produites sur des comptes et récepteurs de recette. [Menu natif sur Core 2026.11.2 en français](recette-03/diagnostics-menu-fr.png) · [Menu natif sur Core 2026.10.0 en anglais](recette-03/diagnostics-menu-en.png)

## Qualification

### Home Assistant

- **115 tests Python unitaires** réussis, dont quatre tests ciblant le journal. Ils couvrent les répétitions, le redémarrage, la borne de taille, la purge, l’échec d’écriture et l’effacement pendant une nouvelle réception.
- **12 scénarios du planificateur** sur chacun des deux Core, dont le banc de 18 000 occurrences et 120 règles et les parcours de remise, retrait, déduplication et reprise.
- **14 scénarios v2** supplémentaires réussis sur chacun des deux Core. La variante globale de 120 règles a relevé un timer et des médianes de 35,3 ms et 37,6 ms, respectivement.
- **Hassfest 2026.11.2** a validé localement le manifeste, les dépendances, les services et les traductions, avec zéro intégration invalide.
- **Core 2026.10.0 et 2026.11.2 isolés.** Téléchargement natif réussi sur les frontends anglais et français, respectivement. Les essais ont couvert deux entrées et deux téléphones, le refus d’accès à un utilisateur standard, la confidentialité, l’échec injecté du disque de diagnostic, le retrait v2, la lecture et l’effacement administrateur. Le redémarrage de Core a restauré le journal et l’entité d’événement est restée en attente d’une publication nouvelle. Après effacement, le calendrier, le retrait des états et le curseur qui déduplique l’événement sont restés opérationnels.
- Les 534 tests JVM, Lint sans erreur et les qualifications Android documentées sont des preuves de passation. Ils n’ont pas été relancés. Les qualifications du contrat v2 du macro-lot précédent restent la référence pour les huit déclencheurs et les deux conditions. [Qualification du macro-lot 02](MACRO_LOT_02_QUALIFICATION_V2.md)

### Reprise Android à réseau inchangé

Sur API 26 avec Core 2026.11.2 et l’APK exact, le banc a forcé neuf résultats transitoires infructueux mêlant 404, 408 et 503. Le délai programmé du successeur était de **3 599,926 s** au relevé, puis le banc a avancé cette échéance. Après retour du serveur, la dernière projection pertinente a été reçue **0,18 s** après lancement du travail rendu éligible. Android a confirmé le flux, l’alarme locale a sonné et le nom retiré est resté absent. La période silencieuse de quatre secondes après acquittement a été contrôlée sans nouveau statut de panne. Lors de la phase séparée de reconnexion réseau, la projection est arrivée **1,91 s** après réactivation.

La phase initiale a compté 7 statuts et 2 publications. L’ensemble du scénario à deux pannes a compté 20 statuts et 4 publications. Les corps ont totalisé 2 523 octets envoyés et 2 075 reçus. Le scénario de référence Android avait une panne. Le délai d’environ une heure a été confirmé dans WorkManager. L’essai a avancé son échéance et ne constitue pas une attente réelle d’une heure.

Le banc Core a exercé séparément le rejet d’un événement signé expiré et le doublon sans publication supplémentaire. Le rapport Android couvre l’abandon d’un événement arrivé en fin de fenêtre dans sa file. Avec le banc de reprise durable, ces preuves couvrent les deux protections sans mesure physique de l’intervalle de panne.

### Compatibilité des APK sur API 26

- Candidat du lot 03 et nouveau récepteur, Core 2026.11.2. Association directe, calendrier signé, catalogue, événement et filtres graphiques réussis avec l’APK exact.
- APK de référence du lot 02 et nouveau récepteur, Core 2026.11.2. L’association et l’acquittement du calendrier ont été atteints. L’APK d’instrumentation du lot 03 a ensuite appelé une signature Kotlin absente de l’ancien binaire. Les événements et le catalogue de l’ancien APK restent à qualifier avec un banc compatible. Les tests signés de Core ont accepté les deux versions de projection sur le nouveau récepteur.

Les résultats bruts de l’instrumentation et le banc adapté en lecture seule depuis Android restent dans `.venv/macro03-android`. Ils sont distincts du dépôt Android et de ses preuves historiques.

### Rejeu API 37

Le nouvel AVD de recette a démarré sous Windows. Les deux APK de recette existants nécessaires à l’instrumentation se sont installés. L’association, la projection signée initiale en génération 1 et le marqueur de retrait en attente pendant la panne ont été atteints. La commande de redémarrage a cessé de répondre dans la fenêtre du banc. Le transport ADB a ensuite été observé hors ligne et la reconnexion ciblée n’a pas rétabli une session exploitable.

**Incident du banc observé, qualification API 37 incomplète.** Le second identifiant de démarrage, la restauration Android de la demande et son acquittement n’ont pas été observés. Aucun défaut applicatif de retrait n’est établi par cet essai. La preuve antérieure de retrait après redémarrage réel sur API 26 reste valable pour ce couple déjà qualifié.

### Événement P.2

La passation Android établit qu’un rejeu a produit un unique événement dans la catégorie attendue. Le diagnostic Android peut suivre lecture audio, production, mise en file, écriture et réponse avec ses références locales. Le nouveau récepteur distingue réception, déduplication ou rejet, production de la réponse et publication native avec la séquence de l’événement. Les journaux se rapprochent par heure et type sur un essai isolé. Leurs exports ne partagent pas d’identifiant unique. La cause de l’absence historique reste inconnue.

## Mesures Home Assistant

| Banc | Core 2026.10.0 | Core 2026.11.2 |
| --- | ---: | ---: |
| Référence publique, 12 projections HTTPS signées, médiane | 30,77 ms | 28,46 ms |
| Candidat, 12 projections HTTPS signées, médiane du passage final | 31,56 ms | 29,64 ms |
| 18 000 occurrences, 120 règles filtrées, médiane de la référence | 2,0 ms | 1,9 ms |
| Même charge, diagnostics actifs, médiane | 3,2 ms | 2,3 ms |
| Premier armement référence / candidat | 4,5 / 9,1 ms | 4,3 / 7,3 ms |
| Écritures et taille | 1 écriture pour 121 lignes, 29 200 octets | 1 écriture pour 121 lignes, 29 200 octets |
| Écriture du lot / export / purge | 16,55 / 0,77 / 17,49 ms | 15,37 / 0,65 / 19,36 ms |
| Agrégation de 1 000 erreurs identiques en une ligne | 3,93 ms | 3,11 ms |
| Timers du planificateur | 1 | 1 |

Le banc du planificateur simule l’écriture du store fonctionnel et mesure le disque réel pour le journal. L’augmentation de coût du premier armement correspond à 120 observations initiales groupées. L’écriture différée s’effectue hors du calcul des échéances et ne crée aucune communication réseau. Les temps HTTPS incluent l’exécution des routes Core et les écritures fonctionnelles. Les mesures de ce poste de travail et des AVD ne permettent aucune estimation de l’autonomie réelle.

La suite unitaire se lance avec `python -m unittest discover -s tests -q`. Avec Python 3.14, le Core ciblé et la racine du dépôt dans `PYTHONPATH`, utiliser `tests/qualify_advanced_scheduler.py` avec `HOREVEIL_DIAGNOSTIC_BENCH=1`, `tests/qualify_forecast_targets.py` et `tests/real_diagnostics.py`. L’option `--baseline` du dernier script extrait le commit public exact dans un profil temporaire. L’option `--channel chrome` vérifie le téléchargement natif.

## Audit et passation

Le cycle supplémentaire autorisé a été confié à `quality-high`, avec revue Android et HA en lecture seule. La revue a remonté la perte de certains rejets du calendrier signé, la portée des rejets authentifiés sans destination et l’affichage prématuré d’une prévision v2 reçue en avance. La correction traite les rejets à la portée réellement observée et laisse la prévision v2 en attente jusqu’à son heure de génération.

**Contre-audit HA favorable.** Les trois corrections ont été confirmées, ainsi que l’isolation concurrente de l’effacement du journal et du stockage fonctionnel. Le contre-audit a vérifié le passage à l’état valide à l’échéance existante et le traitement des refus MIME, taille et délai. Aucun P1 ou P2 HA ne subsiste dans le périmètre revu. Budget consommé par cette intervention commune, un audit indépendant, un cycle de correction et un contre-audit. Le cycle Android antérieur reste celui consigné dans la passation.

**P2 Android ouvert.** Un 403 durable sur le statut signé fourni par un proxy peut entretenir les réessais de synchronisation d’état et de retrait. Le client traite ce résultat comme indisponible et le Worker relaie les échecs au plafond horaire. Le cas Core ambigu pendant le chargement a été documenté sur la route calendrier. Une réponse d’intermédiaire isolée peut être transitoire. La passation Android doit établir une règle bornée pour un refus durable sur le statut, préserver le retrait déjà enregistré et permettre sa relance manuelle après rétablissement. Les contre-essais doivent séparer 401 du récepteur, 403 durable de l’intermédiaire, 403 de chargement calendrier, 404/408 et 5xx transitoires. Ils doivent vérifier la programmation des alarmes et la reprise après autorisation.

Les points d’entrée Android sont `PairingHttpsClient.kt` pour la classification du statut, `SyncRecovery.kt` pour le relais au plafond et `HomeAssistantStates.kt` pour le maintien du retrait en file. Le P2 est établi par lecture du code pour un 403 persistant. Aucune durée réelle ni répétition horaire sur le téléphone physique n’a été mesurée pour ce cas.

## Recette Galaxy S25+ et observation de 48 heures

1. Sur une instance de recette distincte, vérifier la révision Android `c757a619b921`, la version transmise à Horéveil et le résultat daté du test manuel.
2. Armer un déclenchement autour de l’heure de réveil et laisser le téléphone se mettre en veille. Rejouer une échéance valide, un déplacement, un retrait et une condition négative à couverture complète.
3. Interrompre le serveur de recette à réseau inchangé, modifier deux fois un réveil autorisé, puis observer une sonnerie locale et rétablir le serveur. Vérifier la dernière projection et l’absence de restitution d’événements périmés. Contrôler le retrait après redémarrage du téléphone.
4. Télécharger les deux rapports techniques, rapprocher les observations UTC, puis effacer les journaux côté Android et HA. Vérifier les associations, consentements, projections et prochaines échéances.
5. Relever à 0, 24 et 48 h la batterie et les durées d’activité Horéveil dans les statistiques Samsung. Consigner charge, écran, sonneries, pannes HA, changements réseau et éventuelles restrictions constructeur. Séparer les intervalles traversés par une recharge. Comparer à un usage proche du lot 02 si la référence est disponible.

La recette physique relève de l’utilisateur. Après décision sur le P2, levée ou acceptation explicite de la réserve API 37 et validation du rapport, la livraison pourra être pilotée avec un prompt autonome par dépôt pour enchaîner consolidation, sauvegarde GitHub, CI et publication conditionnelle. La préparation actuelle s’arrête à la livraison locale et au rapport.
