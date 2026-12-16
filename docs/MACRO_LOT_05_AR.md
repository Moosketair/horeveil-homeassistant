# 05.A.R — Finalisation graphique et compatibilité Lovelace

Branche locale `codex/05-a-lovelace`, point de départ `d25b2f63c945`. Le lot concerne la carte **Prochain réveil**, son éditeur et les maquettes Lovelace. [Architecture et matrice 05.A](MACRO_LOT_05_A.md)

## Rendu

L’heure utilise des chiffres tabulaires et occupe la première place. Le compact combine une marge courte et une composition en deux colonnes lorsque la largeur le permet. Le standard conserve une lecture verticale et l’horizontal place les précisions à côté de l’heure. Les textes peuvent se replier et la taille de l’heure s’adapte aux cartes réglées sur trois colonnes. Les fonds et bordures viennent de `ha-card`. Les couleurs par défaut viennent de `--primary-text-color` et `--secondary-text-color`. Le titre, l’icône, l’accent facultatif et la visibilité des champs restent disponibles dans l’éditeur.

À largeur identique sur le premier comparatif sous Core 2026.10, le compact passe de 246 à 164 px de haut pour 183 px de large et le standard de 235 à 201 px pour 246 px de large. L’horizontal mesure environ 160 px de haut pour 500 px de large. Les quatre maquettes reprennent la hiérarchie. Les trois cartes suivantes figurent uniquement dans la planche. [Maquettes HTML](05A_MAQUETTES.html)

## Compatibilité

Le formulaire `ha-form` reçoit son schéma et ses données initiaux avant son insertion dans le DOM. Core 2026.10 pouvait lancer son rendu avant que Lovelace ait transmis la configuration et `hass`. Le test de l’éditeur vérifie cet ordre.

Sous Core 2026.10.0, une coupure complète du navigateur a reproduit une promesse rejetée à la reconnexion. La trace rattache `unsubscribe_events` à l’ancien abonnement `persistent_notification/subscribe` de Home Assistant. Sur la nouvelle connexion, l’identifiant visait une commande ordinaire, notamment `brands/access_token`. Core a renvoyé `not_found / Subscription not found`. Le témoin à carte Markdown native reproduit le rejet du désabonnement des notifications en plus du rejet provoqué par la sonde, qui appelle l’ancien désabonnement avant l’acquittement du réabonnement. La carte Horéveil s’appuie sur les états fournis par Lovelace et n’émet aucun désabonnement WebSocket. La course native reste une réserve de Core 2026.10. Le banc journalise les exceptions et garde un contrôle strict des erreurs de page.

## Contrôles communs

- 8 tests Node et 115 tests Python portables réussis.
- Sur chacun des deux Core, 2 tests de projection et 14 tests sur les prévisions réussis.
- Extraction HACS 2.0.5 réussie pour l’installation neuve et la mise à jour par archive locale.
- Contre-audit indépendant **PASS ciblé avec réserve réseau**. Le rejeu en mémoire couvre l’initialisation du formulaire, l’accent explicite et sa suppression, la visibilité de l’heure, l’isolation des sources, le masquage après coupure et la libération des écouteurs.

Les captures proviennent de Core jetables sous Chrome. Elles utilisent des téléphones et des prévisions synthétiques. Les preuves sont dans `C:\Users\moosk\Documents\Codex\artefacts-projets\horeveil-homeassistant\captures\05AR`. La lisibilité sur tablette murale a été appréciée par redimensionnement dans Chrome. La lecture à distance sur un appareil physique relève de la validation du pilote.

La réserve beta.2 sur les conditions d’absence avec filtres incompatibles reste une correction obligatoire avant la livraison finale du macro-lot 05.

## Qualification et verdict

| Banc navigateur | Résultat |
| --- | --- |
| Core 2026.10.0, frontend 20260930.2 | **PASS** du parcours Horéveil avec suspension et reprise du WebSocket par le client natif. Aucun `TypeError` à l’ouverture ni à la réouverture de l’éditeur. Sortie 0 au contrôle des erreurs JavaScript. Réserve native maintenue pour une coupure complète du navigateur. |
| Core 2026.12.0, frontend 20261125.4 | **PASS** du même parcours, sortie 0 au contrôle des erreurs JavaScript. |

La matrice couvre les trois formats dans Sections et Masonry, les thèmes clair et sombre et des fenêtres de 390, 900 et 1360 px. La vue Sections à trois colonnes est également vérifiée à 390 px. Le banc contrôle les débordements horizontaux et la hauteur relative des cartes. Les deux parcours couvrent l’aperçu immédiat, la visibilité d’un champ, la sauvegarde, la réouverture, deux sources distinctes, l’expiration, la fenêtre vide couverte, le retrait du partage pendant la coupure WebSocket, le rechargement et l’exclusion des attributs privés de Recorder.

**Verdict 05.A.R soumis au pilote · PASS avec réserve sur la reconnexion native de Core 2026.10.0.** Le diagnostic de coupure globale a également rencontré, lors de certaines tentatives, un état « Erreur de configuration » sur le rechargement immédiat. Cette observation reste attachée au scénario de coupure globale. Le rechargement après suspension et reprise WebSocket contrôlées passe sur les deux Core.

Les profils jetables et leurs certificats temporaires ont été retirés. Les environnements existants ont servi aux essais. Espace libre sur C: de 413,55 Gio au départ et 415,06 Gio en clôture, pour un seuil de vigilance de 149 Gio.

Le commit local regroupe la carte et son éditeur, la planche HTML, les deux bancs de tests modifiés et ce rapport.
