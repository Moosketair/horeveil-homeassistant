# Horéveil pour Home Assistant

[English release notes](docs/RELEASE_0.5.3-beta.1.en.md) · [English diagnostics guide](docs/DIAGNOSTICS.en.md)

La préversion **0.5.3-beta.1** ajoute les automatisations avancées et le contrat signé `horeveil_state` v2. [Notes de la préversion](docs/RELEASE_0.5.3-beta.1.md) · [English release notes](docs/RELEASE_0.5.3-beta.1.en.md)

La préversion **0.5.4-beta.2** corrige la sélection des réveils dans les automatisations avancées. [Notes 0.5.4-beta.2](docs/RELEASE_0.5.4-beta.2.md) · [Guide des diagnostics](docs/GUIDE_DIAGNOSTICS.md)

La préversion **0.6.0-beta.3** ajoute quatre cartes Lovelace en lecture seule et corrige les conditions d’absence avec des filtres incompatibles. [Installation et configuration des cartes](docs/RELEASE_0.6.0-beta.3.md) · [English release notes](docs/RELEASE_0.6.0-beta.3.en.md)

La préversion **0.6.0-beta.1** consolide les flux Horéveil → Home Assistant. [Notes et mise à jour HACS](docs/RELEASE_0.6.0-beta.1.md) · [English release notes](docs/RELEASE_0.6.0-beta.1.en.md)

Horéveil reçoit les instantanés `calendar_snapshot` v1 de l’application Android par synchronisation directe ou via un relais local comme Node-RED. Chaque entrée expose un calendrier en lecture seule et des capteurs alimentés par son dernier instantané valide.

La version **0.4.0** requiert **Home Assistant 2026.10.0** ou ultérieur. Elle ajoute la synchronisation automatique du calendrier par association HTTPS signée et le choix des réveils à partager. Le panneau natif Horéveil permet d’identifier et de renommer les téléphones, de choisir une source par entrée et de révoquer une association. Le webhook local historique reste disponible.

**0.5.1-beta.2** simplifie les libellés des déclencheurs d’appareil Horéveil sur Home Assistant **2026.10.0** ou ultérieur. Le nom personnalisé dans Home Assistant est pris en compte et les homonymes sont qualifiés lorsque c’est nécessaire. Pour limiter les menus Réveil et Mode, choisissez directement l’appareil de la catégorie. Le formulaire global conserve ses listes indépendantes et affiche une aide pour ce parcours. Les automatisations existantes restent utilisables avec l’APK **2.7.4 build 2**, révision `d28519f3fb74`. [Notes de la préversion](docs/RELEASE_0.5.1-beta.2.md) · [Installation et exemples](docs/GUIDE_EVENEMENTS_TEMPS_REEL.md)

La série de préversions **0.5.2** ajoute des états par téléphone et par catégorie, ainsi que des calendriers de catégorie à 60 jours. Ces fonctions utilisent la connexion directe signée avec un APK Horéveil Android compatible avec `horeveil_state` v1. Les nouveaux partages sont désactivés par défaut. Les sources existantes restent utilisables pour le calendrier global. [Notes de la bêta 3](docs/RELEASE_0.5.2-beta.3.md) · [Activation](docs/RELEASE_0.5.2-beta.1.md) · [Contrat de synchronisation](docs/ETATS_HOME_ASSISTANT_V1.md)

[Notes de la stable 0.4.0](docs/SYNCHRONISATION_DIRECTE_3C4C4.md#notes-de-version-040).

Ce dépôt est distribué sous [licence MIT](LICENSE).

<!-- ha-marketplace:exclude-start -->
## Installation

Le parcours ci-dessous installe la stable **0.4.0**. Pour choisir explicitement la bêta, suivez le [guide de la préversion](docs/GUIDE_EVENEMENTS_TEMPS_REEL.md#installer-la-préversion).

Si Horéveil est déjà installé, sauvegardez Home Assistant et relevez les identifiants de son calendrier et de ses quatre capteurs. Gardez l’entrée existante et mettez à jour avec le même canal d’installation. Après redémarrage, vérifiez les cinq entités et la réception depuis votre source actuelle. Un instantané encore frais reste visible sans nouvel envoi. Les configurations webhook existantes conservent leur source et leurs identifiants.

### Home Assistant 2026.11 et ultérieur · Marketplace

1. Ouvrez **Paramètres → Marketplace**, puis **Ajouter à partir d’un lien**.
2. Connectez votre compte GitHub si Home Assistant vous le demande, puis ajoutez [Moosketair/horeveil-homeassistant](https://github.com/Moosketair/horeveil-homeassistant). Sélectionnez **Intégration** si le type est demandé.
3. Ouvrez **Horéveil** et sélectionnez **Installer** ou **Mettre à jour**. Vérifiez que la version proposée est **0.4.0** et redémarrez si Home Assistant le demande. Si vous suivez les préversions, désactivez-les pour revenir au canal stable.

Consultez la [documentation Marketplace](https://www.home-assistant.io/integrations/marketplace/#custom-repositories).

### Home Assistant 2026.10.x · HACS

1. Dans **HACS → ⋮ → Dépôts personnalisés**, ajoutez [Moosketair/horeveil-homeassistant](https://github.com/Moosketair/horeveil-homeassistant) avec le type **Intégration**.
2. Ouvrez **Horéveil**. Sélectionnez **Télécharger** ou **Mettre à jour** et vérifiez que la version proposée est **0.4.0**. Pour remplacer une bêta, utilisez au besoin **⋮ → Retélécharger → Besoin d’une autre version ?** et sélectionnez **0.4.0**.
3. Redémarrez Home Assistant. Sur une installation existante, vérifiez la réception du webhook si cette source est utilisée, avant de choisir éventuellement la synchronisation directe.

Consultez la [documentation HACS](https://www.hacs.xyz/docs/faq/custom_repositories/).

### Installation manuelle

Depuis l’archive source de la version **0.4.0**, copiez `custom_components/horeveil` dans le répertoire de configuration de Home Assistant, de façon à obtenir `<config>/custom_components/horeveil/manifest.json`, puis redémarrez. Le [guide de retour arrière](docs/SYNCHRONISATION_DIRECTE_3C4C4.md#retour-arrière) décrit la restauration d’une installation existante.
<!-- ha-marketplace:exclude-end -->

## Configuration

1. Dans **Paramètres → Appareils et services → Ajouter une intégration**, recherchez **Horéveil**.
2. Validez la création de l’entrée. Les identifiants affichés servent uniquement si vous utilisez le webhook local.

### Synchronisation directe

1. Dans le panneau **Horéveil**, en tant qu’administrateur, sélectionnez une adresse HTTPS Home Assistant accessible depuis Android et dont le certificat est reconnu par le téléphone.
2. Sur Android, ouvrez **Réglages → Intégrations → Home Assistant**. Scannez le QR du panneau ou saisissez l’invitation. Comparez les codes, approuvez dans Home Assistant puis confirmez sur Android. Une association directe existante peut être conservée.
3. Dans **Synchronisation du calendrier**, sélectionnez le téléphone comme source de l’entrée. Une association directe peut alimenter une seule entrée. Changer de source vide la projection de l’entrée et conserve ses entités. La nouvelle source la repeuple au prochain envoi accepté.
4. Sur Android, activez le partage et sélectionnez individuellement les réveils à envoyer. Les modifications déclenchent une synchronisation automatique. Pour le premier envoi, vous pouvez utiliser **Synchroniser maintenant** et vérifier la date de réception dans Home Assistant.

### Téléphones associés

Le panneau affiche les informations que le téléphone transmet, selon sa version d’Horéveil et les données disponibles. Vous pouvez modifier le **Libellé du téléphone** dans Home Assistant. Vider le libellé rétablit le nom généré. Sur un Android compatible, **Vérifier l’association** peut actualiser la fiche sans activer le partage du calendrier.

Pour retirer l’accès d’un téléphone, sélectionnez **Révoquer** dans le panneau et confirmez. La révocation coupe les envois signés de cette association et retire sa projection active. Pour réutiliser le relais historique pour cette entrée, choisissez explicitement **Webhook local**. Les destinations webhook configurées sur Android sont indépendantes de l’association directe.

### Webhook local

L’entrée utilise le webhook tant que vous n’avez pas choisi un téléphone comme source directe. Pour conserver ce mode, utilisez les identifiants affichés pendant la configuration, stockez-les dans votre gestionnaire de secrets, puis configurez le [relais Node-RED](docs/NODE_RED.md). Le premier instantané accepté lie la projection à son installation Android. Les destinations webhook de l’application restent disponibles indépendamment de la source choisie dans Home Assistant.

Le webhook natif accepte les POST sur le réseau local. L’en-tête `X-Horeveil-Token` apporte une authentification indépendante du chemin secret. Gardez le trajet Node-RED → Home Assistant sur le LAN. Si un proxy public dessert Home Assistant, bloquez-y le chemin de ce récepteur et excluez ce chemin, les en-têtes et le corps des journaux.

Le Core peut journaliser des identifiants de webhook lors de certains rejets, voire le début d’un corps en mode debug. Pour écarter ces traces natives, ajoutez ce réglage à la section `logger` de `configuration.yaml` avant la mise en service. Il s’applique à tous les webhooks natifs. Voir le [code du webhook Home Assistant](https://raw.githubusercontent.com/home-assistant/core/2026.11.2/homeassistant/components/webhook/__init__.py) et la [configuration de Logger](https://www.home-assistant.io/integrations/logger/).

```yaml
logger:
  logs:
    homeassistant.components.webhook: critical
```

## Réception et stockage

Le récepteur applique le [contrat Android v1](docs/CALENDAR_SNAPSHOT_SCHEMA_V1.md), y compris sa limite de 1 Mio et le calcul de la fenêtre en jours locaux. Les extensions JSON sont conservées. Une révision identique est un doublon si son contenu JSON est égal, indépendamment de l’ordre des clés et des espaces. L’ordre des tableaux compte.

| HTTP | Résultat |
| --- | --- |
| 200 | `accepted` après écriture confirmée, ou `duplicate` sans nouvelle écriture. |
| 400 / 408 / 413 / 415 | JSON invalide, délai de lecture dépassé, corps trop grand ou type/encodage HTTP non pris en charge. |
| 403 | Jeton absent ou incorrect. |
| 409 | Révision ancienne, conflit à révision identique ou autre installation. |
| 503 | Récepteur ou stockage indisponible. |

Home Assistant peut répondre avec un 200 vide pour un chemin inconnu ou un appel distant bloqué. Le relais doit confirmer la présence du résultat attendu avant de répondre positivement à Android.

Le stockage natif `Store` garde le texte JSON d’origine et la date de réception séparément, avec écriture atomique. Les états internes sont `empty`, `fresh` et `expired`. Dès `expires_at`, le snapshot cesse d’être disponible comme donnée courante. Il reste sur disque pour conserver l’identité et la dernière révision, y compris après redémarrage. La suppression de l’entrée efface son snapshot. Un changement de source dans le panneau efface la projection actuelle et conserve l’entrée ainsi que ses entités.

## Calendrier Horéveil

Dans le panneau **Calendrier**, sélectionnez **Horéveil**. Chaque occurrence commence à `sound_start` et suit le fuseau d’affichage de Home Assistant, passage à l’heure d’été et retour à l’heure d’hiver compris. Le créneau dure une minute à l’écran. S’il traverse un recul d’horloge, il est raccourci pour se terminer avant le changement d’heure. La durée affichée est indépendante de la durée réelle de la sonnerie.

Le titre reprend le nom de l’alarme ou **Réveil Horéveil** si le nom ou le catalogue manque. La description indique la catégorie et le mode disponibles. Une révision acceptée remplace les événements précédents. Un report conserve l’identifiant de l’occurrence et déplace son créneau. Un snapshot frais sans occurrence donne un calendrier vide. À l’expiration, ou avant la première réception, le calendrier est indisponible et ne renvoie aucun événement.

### Capteurs de calendrier

| Capteur | Valeur |
| --- | --- |
| Prochain réveil | Horodatage UTC du premier `sound_start` strictement futur. Attributs `name`, `category`, `mode`, `occurrence_id` et `target_at` si transmis. État `unknown` quand le snapshot est frais et qu’il ne reste aucun réveil. |
| Nombre de réveils à venir | Nombre de débuts strictement futurs, y compris `0` pour un snapshot frais vide. |
| Dernière réception du calendrier | Horodatage UTC relevé par Home Assistant pour la dernière révision acceptée et persistée. Disponible après redémarrage et après expiration du snapshot. |
| Fraîcheur du calendrier | `fresh`, `expired` ou `empty`. `empty` indique qu’aucun snapshot n’a encore été accepté. |

Les deux premiers capteurs sont indisponibles si le snapshot manque ou a expiré. Ils évoluent à chaque révision acceptée, au passage d’un début de sonnerie prévu et à l’expiration. Le mode est le rattachement de l’alarme dans le catalogue Android. Le capteur de réception conserve sa valeur lors d’un doublon ou d’un échec de persistance.

## Événements et catalogue de la préversion

La préversion expose une entité globale par entrée Horéveil et une entité événementielle par catégorie partagée. Pour filtrer un arrêt, un report ou un changement de mode, ouvrez **Ajouter un déclencheur → Par type → Appareil → Horéveil**, puis choisissez l’appareil Horéveil, le téléphone ou la catégorie. [Guide des événements](docs/GUIDE_EVENEMENTS_TEMPS_REEL.md) · [Contrat des événements](docs/EVENEMENTS_TEMPS_REEL.md) · [Contrat du catalogue](docs/CATALOGUE_EVENEMENTS_V1.md)

### Recette sur Home Assistant

1. Sur une instance de recette, installez la version candidate par-dessus la version installée et redémarrez Home Assistant en conservant l’entrée Horéveil existante. Avec un snapshot encore frais, vérifiez que le calendrier est visible avant tout nouvel envoi.
2. Depuis le Galaxy S25+, partagez deux réveils de recette et synchronisez. Dans **Calendrier**, vérifiez leurs heures de début et ouvrez leurs détails pour contrôler le nom, la catégorie et le mode. Pour une alarme avec crescendo anticipé, comparez l’heure au début sonore.
3. Reportez une occurrence et retirez l’autre du partage. Après la réponse `accepted`, vérifiez que la vue ouverte affiche le report et que le créneau retiré a disparu. Retirez ensuite le dernier réveil partagé en gardant le partage du calendrier actif et vérifiez le calendrier vide.
4. Sur une entrée de recette, envoyez un snapshot synthétique avec une date `expires_at` proche et suspendez les envois. Après cette échéance, vérifiez que le calendrier est indisponible et que l’action `calendar.get_events` ne renvoie rien pour la période testée. Vérifiez le même état après redémarrage, puis la récupération à la réception d’une révision fraîche.
5. Avec deux réveils proches, vérifiez le prochain réveil et le compteur dans les entités Horéveil. Laissez passer le premier début sonore et vérifiez que les deux capteurs évoluent sans nouvel envoi. Après un redémarrage et après expiration, vérifiez que la dernière réception affiche toujours le même horodatage.

## Guides de recette

- [Déclencheurs et conditions avancés](docs/DECLENCHEURS_AVANCES.md) · [English guide](docs/ADVANCED_AUTOMATIONS.en.md) · [Qualification locale du contrat v2](docs/MACRO_LOT_02_QUALIFICATION_V2.md)

La [synchronisation directe 3C4C.4](docs/SYNCHRONISATION_DIRECTE_3C4C4.md) utilise le [profil d’appairage signé 3C4C.3](docs/APPAIRAGE_NATIF_3C4C3.md). Les guides 3C4B décrivent les bancs antérieurs.

## Tests Python ciblés

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-test.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Les tests partent de l’exemple Android copié dans le contrat. Ils utilisent de vraies requêtes HTTP via aiohttp sur la boucle locale et un double de test pour les API Home Assistant, avec des écritures sur disque pour la restauration. Le guide 3C4C.4 indique les commandes pour Core isolé et les vérifications réellement exécutées. Les validations HACS et hassfest sont configurées dans GitHub Actions.
