# 05.A — Socle Lovelace Horéveil

La recette utilisateur de la beta.2 constitue le point de départ. Le prototype ajoute la carte **Horéveil · Prochain réveil** au sélecteur Lovelace. Dans son éditeur, choisir le téléphone, le format et les informations à afficher. Le titre, l’icône et la couleur d’accent sont propres à chaque carte.

[Inventaire des données et limites](05A_DONNEES.md) · [Planche des quatre maquettes](05A_MAQUETTES.html)

## Architecture

Le capteur de projection suit une seule entrée et un seul flux signé. Une lecture de cette entité dans HA donne accès aux prévisions partagées de ce téléphone entier. Les autres entités restent utilisables. Le navigateur reçoit les changements via le mécanisme natif `hass.states`. La carte et l’éditeur ne consultent aucun endpoint Android.

Trois modules ES se chargent localement. `model.js` réunit le choix de source, les libellés FR/EN, le temps civil, le calcul d’occurrence et les règles de couverture. Le composant visuel fournit les dimensions Sections et Masonry, les variables de thème et une minuterie locale. L’éditeur utilise le formulaire et les sélecteurs natifs HA ainsi que l’événement Lovelace `config-changed`. Les composants web natifs permettent de livrer le prototype directement dans le dépôt Python. TypeScript et Lit demanderaient ici une chaîne de compilation ou une dépendance supplémentaire. Leur adoption pourra être réévaluée si la complexité des trois cartes suivantes le justifie. [API des cartes personnalisées](https://contributors.home-assistant.io/frontend/custom-ui/card/)

Le tri retient l’heure cible future la plus proche, puis le plus petit identifiant d’occurrence en cas d’égalité. Un son progressif peut donc avoir commencé avant la cible. Une option montre les deux horaires. La carte ne déduit aucun type audio précis. L’absence de rappel prévu et de couleur de catégorie dans le contrat explique leur omission dans l’éditeur. Les textes de l’état vide distinguent couverture insuffisante, expiration, partage désactivé et indisponibilité. Un filtre individuel dont l’autorisation n’est plus vérifiable conduit à une couverture inconnue.

La présentation automatique exige une source unique. Les filtres sont attachés à une entité précise. La déconnexion masque les valeurs du cache de la session. Le retour en ligne attend une nouvelle collection d’états. La minuterie recalcule le temps restant depuis les instants absolus et se libère au démontage.

## Distribution et mise à jour

Conserver le dépôt HACS de type **Intégration**. Les trois modules résident dans `custom_components/horeveil/frontend`. Quand le frontend HA est chargé, Core sert uniquement ce répertoire statique et enregistre le module principal. L’URL de tout l’arbre contient une empreinte des sources JS, ce qui renouvelle aussi le cache des imports relatifs lors d’une mise à jour. Un dépôt HACS de type Tableau de bord imposerait deux installations et une compatibilité de versions à gérer pour ce capteur. [Structure HACS d’une intégration](https://www.hacs.xyz/docs/publish/integration/)

Pour la future livraison, télécharger l’intégration depuis sa fiche HACS, redémarrer Core, recharger le tableau de bord puis ajouter « Horéveil · Prochain réveil ». Une mise à jour suivra le même parcours sur la fiche existante. Le banc hors ligne a exécuté la méthode d’extraction du ZIP officiel HACS 2.0.5 sur une archive candidate, en installation neuve puis par-dessus l’archive Git de la beta.2. Les 46 fichiers installés correspondent octet pour octet aux sources. La sélection d’une nouvelle release via GitHub exige une future livraison autorisée. Le manifeste reste en 0.6.0-beta.2 pour ce prototype.

## Passation proposée

Après validation graphique et technique du pilote, ouvrir 05.B pour « Mes réveils ». Son modèle devra distinguer un réveil autorisé sans occurrence et un réveil dont l’activation individuelle est inconnue. La réservation beta.2 sur les conditions d’absence avec filtres incompatibles reste à corriger isolément avant la livraison finale du macro-lot 05.

## Qualification du 16 décembre 2026

**Décision 05.A — prototype soumis au pilote, avec réserve sur le premier rendu du formulaire de Core 2026.10.** Les deux parcours fonctionnels aboutissent. La généralisation aux trois autres cartes attend la décision du pilote sur cette réserve et la direction graphique.

| Contrôle | Résultat observé |
| --- | --- |
| Tests Node | 8 réussis. Sélection, égalités, dates et changement d’heure, couverture, retrait, caches déconnectés, filtres et écouteurs. |
| Non-régression Python | 115 tests portables réussis. Les deux tests de projection et les 14 tests ciblés sur les prévisions réussissent sur chacun des deux Core. |
| Core 2026.12.0, frontend 20261125.4 | PASS du banc navigateur, incluant la base Recorder. |
| Core 2026.10.0, frontend 20260930.2 | Assertions fonctionnelles PASS et sortie 0. Réserve reproductible au premier rendu de `ha-form` à l’ouverture et à la réouverture, avec `TypeError: e is not iterable` dans le calcul de visibilité du schéma natif. L’aperçu apparaît et les modifications sont sauvegardées. Une erreur de page non descriptive `Object` a également été journalisée pendant le parcours avec coupure forcée. |
| Distribution | Extraction HACS 2.0.5 locale, installation et mise à jour PASS. Chargement du module automatique sur les deux Core. La transaction distante de téléchargement d’une nouvelle version reste à qualifier à la livraison. |
| Contre-audit indépendant quality-high | FAIL initial, puis PASS ciblé avec réserves après un cycle. Le cache HA après déconnexion, le transfert des filtres entre sources, les options homonymes et la fixture de retrait v2 ont été corrigés. Le contre-auditeur a rejoué les scénarios sur les modules et vérifié la libération des écouteurs après vingt cycles. Un libellé fabriqué pour imiter exactement un autre libellé déjà suffixé reste un cas limite. |

Sur chaque Core, Chrome a ouvert un tableau de bord Sections puis Masonry avec deux téléphones associés au récepteur local, en envoyant des états synthétiques signés. La campagne couvre les largeurs de 390, 900 et 1360 px, le thème clair et sombre, le premier rendu de l’aperçu, deux titres successifs, le masquage de l’heure avant sauvegarde, le rechargement et la réouverture. Elle couvre aussi le passage d’un premier son anticipé à un son à la cible, la fenêtre vide couverte, l’expiration, la perte de connexion, le retrait pendant la coupure, la reconnexion, puis le retrait total. Le téléphone voisin conserve sa propre prévision. Une requête dans la base Recorder de chaque profil retrouve des lignes de statut du capteur et vérifie l’exclusion des attributs de prévision.

Le décompte et son réveil après suspension reposent sur l’heure absolue du navigateur. Les vérifications de changement d’heure ont porté sur la logique temporelle. La veille physique d’une tablette et une observation prolongée sur dalle OLED restent à apprécier lors de la recette humaine. Les preuves visuelles sont conservées dans `C:\Users\moosk\Documents\Codex\artefacts-projets\horeveil-homeassistant\captures\05A` : une planche de maquettes et, pour chaque Core, les trois formats, l’éditeur et ses options.

### Fichiers du lot

- Intégration : `custom_components/horeveil/__init__.py`, `lovelace.py`, `card_forecast.py`, `state_entities.py`, `state_sensor.py`, `translations/fr.json`, `translations/en.json`.
- Frontend : `custom_components/horeveil/frontend/model.js`, `editor.js`, `horeveil-next-alarm.js`.
- Qualification : `tests/lovelace-model.test.mjs`, `tests/qualify_card_forecast.py`, `tests/qualify_lovelace_hacs.py`, `tests/real_lovelace.py`, `tests/test_pairing_ha.py`.
- Documentation : `docs/05A_DONNEES.md`, `docs/05A_MAQUETTES.html`, `docs/MACRO_LOT_05_A.md`.

Branche locale `codex/05-a-lovelace`, issue de `7dbcd2dd624a`. Les changements locaux antérieurs de README.md et AGENTS.md préexistaient au lot. Les environnements Python et le navigateur existants ont servi aux essais. Espace disponible initial de 415,75 Gio, puis 416,86 Gio en clôture, au-dessus du seuil de vigilance de 149 Gio. Les profils Core jetables et leurs certificats ont été retirés. Les captures occupent moins de 0,4 Mio.
