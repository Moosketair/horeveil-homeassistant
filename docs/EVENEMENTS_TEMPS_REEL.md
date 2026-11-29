# Horéveil · Contrat `horeveil_event` v1

Le flux v1 transmet des transitions confirmées sur Android à une entité `event` par entrée Horéveil. Un arrêt volontaire signale une action d’arrêt sur un épisode dont le lecteur audio a démarré. Le lever de la personne reste inconnu. Le [calendrier v1](CALENDAR_SNAPSHOT_SCHEMA_V1.md) continue de fournir les prévisions.

## Format

Un objet JSON UTF-8 de **4 096 octets maximum**, sans compression, avec `Content-Type: application/json`. La v1 rejette les clés inconnues ou répétées, les valeurs `null`, les tableaux et les objets imbriqués. Les UUID sont non nuls, canoniques et en minuscules. Les instants utilisent `AAAA-MM-JJThh:mm:ss[.ffffff]Z`, avec zéro à six décimales et une date valide. Les libellés sont facultatifs, imprimables, non blancs, de 128 octets UTF-8 maximum et associés à l’identifiant correspondant.

Android tronque les instants à la microseconde avant de sérialiser le corps.

| Champ commun obligatoire | Règle |
| --- | --- |
| `event`, `schema_version` | `horeveil_event` et entier `1`. |
| `installation_id` | UUID stable de l’installation associée. Réutiliser l’identité du calendrier. |
| `stream_id` | UUID d’époque fourni par le statut de l’association et réservé à cette affectation. |
| `sequence` | Entier JSON de 1 à 9 223 372 036 854 775 807. Attribué durablement à la mise en file, strictement croissant dans cette époque. Les trous sont admis. |
| `event_id` | UUID immuable du fait mis en file. L’identité de livraison comprend l’association et l’époque du flux. |
| `event_type` | Un des dix types ci-dessous. |
| `occurred_at` | Instant UTC du fait sur Android. |
| `action_origin` | `user` ou `automatic`, selon le type. |

Les six types d’alarme exigent `alarm_id` (UUID Android) et `occurrence_id` (clé `alarm_id/AAAA-MM-JJ` du jour nominal). L’occurrence reste stable après report. Ils acceptent les champs facultatifs `target_at`, `alarm_label`, `category_id`, `category_label`, `mode_id` et `mode_label`. `mode_id` requiert `category_id`. Ces valeurs décrivent la transition au moment de sa capture. La cible est l’heure métier de réveil, qui peut différer du début sonore.

| Type | Origine | Autres champs | Fait attesté |
| --- | --- | --- | --- |
| `alarm_started` | `automatic` | `episode_id`, `sound_started_at` | Début confirmé du lecteur, sans rampe progressive au démarrage. |
| `alarm_progressive_started` | `automatic` | `episode_id`, `sound_started_at` | Début confirmé du lecteur, avec rampe réellement appliquée. |
| `alarm_dismissed` | `user` | `episode_id`, `sound_started_at` | Arrêt volontaire validé par le moteur pour le même épisode qui a démarré. Un report silencieux ou une tentative de lecture échouée ne produit pas ce fait. |
| `alarm_snoozed` | `user` | `episode_id`, `snooze_seconds` (entier 1–86 400), `next_at`. `sound_started_at` facultatif. | Report effectivement réarmé. Transmettre la durée demandée et le début sonore effectif du report. |
| `alarm_reminder` | `automatic` | `reminder_id`, `sound_start` | Première soumission réussie du rappel planifié au système. La lecture de la notification reste inconnue. |
| `alarm_skipped` | `user` | Champs communs aux alarmes. | Saut volontaire validé par le moteur. |
| `nap_started` | `user` | `nap_id`, `segment_id` | Sieste effectivement armée. |
| `nap_finished` | `automatic` | `nap_id`, `segment_id` | Échéance du temps de repos confirmée. L’arrêt de sa sonnerie est un autre fait. |
| `nap_cancelled` | `user` | `nap_id`, `segment_id` | Annulation confirmée d’un compte à rebours encore en cours. |
| `mode_changed` | `user` ou `automatic` | `category_id` obligatoire. `previous_mode_id`, `mode_id`, `category_label` et `mode_label` facultatifs. | Sélection effectivement changée dans la transaction métier. Les identifiants de mode, quand tous deux présents, doivent différer. |

`sound_started_at` est au plus tard à `occurred_at`. `next_at` et
`sound_start` suivent strictement `occurred_at`. Pour un mode partagé, une
absence de `mode_id` peut représenter une sélection effacée. Sans les
identifiants autorisés, la réception atteste le changement dans la catégorie
et la sélection reste inconnue. `automatic` pour les modes est réservé aux
futures transitions automatiques confirmées. `alarm_target_reached` et
`alarm_timeout` attendent une transition Android dédiée.

### Identités de transition

- **Épisode d’alarme.** Générer un UUID opaque stable pour un épisode, unique dans l’installation. Les changements de lecteur, de leader ou de focus gardent le même épisode et le même fait de début. Au démarrage du report, le nouvel épisode obtient un autre UUID et conserve l’occurrence. Le report décrit l’épisode qu’il quitte. L’arrêt transporte l’identité de cet épisode et l’heure de son début confirmé. HA peut recevoir l’arrêt seul. Si ses deux types de début arrivent pour un même épisode encore dans la fenêtre récente, HA signale un conflit pour le second.
- **Rappel.** `reminder_id` est l’UUID stable pour une publication initiale planifiée. Un report peut donner lieu à un autre rappel, avec un autre identifiant. Une republication système du même rappel garde l’identité du fait initial.
- **Sieste.** `nap_id` identifie la sieste et `segment_id` identifie son compte à rebours logique. Une prolongation avant échéance conserve le segment. Une prolongation après une fin confirmée ouvre un nouveau segment de la même sieste. Trancher la course entre fin et annulation sous le verrou du moteur avec l’horloge monotone. Les trois événements de sieste sont autonomes.
- **Catégories et modes.** Utiliser les identifiants Android stables, indépendants de leurs libellés. Les identités sont qualifiées par l’installation, le flux est lié à une association et l’entrée HA est choisie par le serveur. Les états, le catalogue et les filtres graphiques relèvent d’évolutions séparées. Les entités par catégorie restent prévues pour 0.5.1, avec une règle de ciblage contre les doubles déclenchements.

### Exemple de report

```json
{
  "event": "horeveil_event",
  "schema_version": 1,
  "installation_id": "00000000-0000-4000-8000-000000000001",
  "stream_id": "00000000-0000-4000-8000-000000000002",
  "sequence": 17,
  "event_id": "00000000-0000-4000-8000-000000000003",
  "event_type": "alarm_snoozed",
  "alarm_id": "00000000-0000-4000-8000-000000000004",
  "occurrence_id": "00000000-0000-4000-8000-000000000004/2026-11-30",
  "category_id": "00000000-0000-4000-8000-000000000005",
  "episode_id": "00000000-0000-4000-8000-000000000006",
  "action_origin": "user",
  "occurred_at": "2026-11-30T06:01:00Z",
  "target_at": "2026-11-30T06:00:00Z",
  "sound_started_at": "2026-11-30T05:57:02Z",
  "snooze_seconds": 300,
  "next_at": "2026-11-30T06:06:00Z"
}
```

### Exemple d’arrêt volontaire

Après le début sonore du report, l’arrêt concerne un nouvel épisode de la
même occurrence. Les libellés et les informations de mode sont omis.

```json
{
  "event": "horeveil_event",
  "schema_version": 1,
  "installation_id": "00000000-0000-4000-8000-000000000001",
  "stream_id": "00000000-0000-4000-8000-000000000002",
  "sequence": 19,
  "event_id": "00000000-0000-4000-8000-000000000010",
  "event_type": "alarm_dismissed",
  "alarm_id": "00000000-0000-4000-8000-000000000004",
  "occurrence_id": "00000000-0000-4000-8000-000000000004/2026-11-30",
  "episode_id": "00000000-0000-4000-8000-000000000009",
  "action_origin": "user",
  "occurred_at": "2026-11-30T06:06:28Z",
  "sound_started_at": "2026-11-30T06:06:00Z"
}
```

## HTTPS signé et autorisation

`POST /api/horeveil/direct/v1/events`, signé avec le tag `horeveil-events-v1`.
Le profil [signé v1](SYNCHRONISATION_DIRECTE_3C4C4.md) vérifie l’association,
la clé P-256, `X-Horeveil-Authorization`, le `Content-Digest` SHA-256, le
nonce UUID v4 et la fenêtre de signature existante. Les composants couverts
sont `@method`, `@target-uri`, `content-type`, `content-digest` et
`horeveil-server-id`. L’URI signée utilise l’origine HTTPS canonique de
l’association et le chemin exact, sans paramètre ni redirection.
Le flux temps réel utilise une limite d’ingress séparée et laisse une marge
dans le registre commun des nonces au calendrier et au statut. Il atteint sa
limite à 48 nonces actifs par association ou 3 072 au total, sous les bornes
existantes de 64 et 4 096.

Le `POST /api/horeveil/direct/v1/status` signé reste accessible avec `{}`.
Pour une association signée active, la réponse ajoute les en-têtes suivants.

| En-tête | Sens |
| --- | --- |
| `Horeveil-Events: 1` | Le récepteur prend en charge la v1. |
| `Horeveil-Events-Access` | `disabled`, `enabled` ou `unavailable` si le registre de réception ne peut pas être vérifié. |
| `Horeveil-Event-Stream-Id` | UUID fourni seulement pour `enabled`. |

Dans le panneau Horéveil, l’administrateur HTTPS choisit pour chaque
association signée l’entrée de destination ou **Désactivée**, puis confirme.
Une entrée peut recevoir plusieurs téléphones. Le réglage est désactivé par
défaut. **Accepter les événements tardifs** est désactivé par défaut et
s’applique au téléphone et à sa destination. Une réaffectation ou une
réactivation après désactivation change l’UUID du flux. Modifier seulement
l’option tardive conserve le flux et son curseur. Un flux ne peut pas être
réinitialisé par une requête du téléphone. L’activation reste indépendante de
la source calendrier. Le corps ne choisit ni l’association ni l’entrée.

## Fraîcheur et réponses

L’âge est calculé à l’arrivée puis juste avant l’écriture de l’état HA.
Entre ces deux points, le temps monotone empêche un recul de l’horloge du
serveur de rajeunir l’événement. Une avance de l’émetteur jusqu’à cinq
secondes incluses est tolérée. Elle est ramenée à l’heure d’arrivée pour
calculer l’âge et déduite de la date limite d’un rappel ou d’un report.
Au-delà de cinq secondes d’avance, le fait est écarté.

| HTTP | Résultat | Reprise |
| --- | --- | --- |
| 200 | `accepted` | Impulsion normale, jusqu’à 30 s incluses. |
| 200 | `accepted_late` | Impulsion tardive, au-delà de 30 s et jusqu’à 120 s incluses, selon l’option serveur. |
| 200 | `duplicate` | Fait déjà consommé, aucune impulsion supplémentaire. |
| 200 | `out_of_order` | Séquence inférieure ou égale au curseur, hors doublon ou conflit encore mémorisé. |
| 200 | `late_disabled`, `future_event`, `expired` | Résultat terminal, aucune impulsion. Expiration stricte après 120 s, ou dès le début sonore d’un rappel ou l’échéance effective d’un report. |
| 200 | `discarded_unavailable` | Curseur acquis, puis entité retirée ou Core arrêté avant publication. Résultat terminal. |
| 400 / 413 | `invalid_event`, `invalid_request`, `body_too_large` | Corriger l’émetteur. Une requête signée rejetée peut avoir consommé son nonce. |
| 401 | `invalid_credential` | Contrôler l’association et la signature, dont le nonce. Interrompre les tentatives si l’association est révoquée. |
| 403 | `installation_mismatch`, `events_not_authorized` | Arrêter pour cette génération. Consulter le statut signé et purger les messages du flux désactivé. |
| 409 | `stream_mismatch`, `event_conflict` | Terminal pour le message. Consulter le statut après un changement de flux. Un conflit de fait appelle un diagnostic local. |
| 422 | `signature_clock` | Vérifier les horloges et redater la signature si le fait est encore frais. |
| 408 / 429 / 503 | `invalid_request` (lecture interrompue), `rate_limited`, `receiver_unavailable`, `event_storage_unavailable`, `pairing_unavailable` | Réessai borné à la durée utile restante, avec `Retry-After` lorsqu’il est fourni et nouveau nonce. Un résultat 503 de stockage peut suivre une écriture durable. |
| 404 / 405 | Ingress sans route compatible, HTTPS absent ou mauvaise méthode | Vérifier le statut, l’adresse et la méthode. Aucune bascule automatique vers le webhook. |

Les acquittements du récepteur portent `result`. Les refus génériques du
transport portent `error`. Le corps et l’identité métier restent identiques
pendant les réessais. Chaque réessai est signé avec un nonce neuf.

Le Store technique atomique, privé et hors sauvegarde HA regroupe par
association la destination, le flux, le curseur, et les 128 dernières
séquences consommées avec leur UUID et leur empreinte SHA-256. L’empreinte
porte sur les champs validés avec clés triées et instants normalisés.
L’identifiant d’épisode est gardé pour les débuts audio récents. Il y a au
plus 64 autorisations actives dans le registre. La fenêtre borne la mémoire
des conflits et des doublons exacts. Le curseur écarte les séquences anciennes
après leur éviction. Une séquence plus haute et recevable passe même si
certaines séquences intermédiaires manquent. Seuls les faits autonomes sont
livrés.

L’écriture doit être confirmée par relecture avant l’impulsion. Une indication
indéterminée, un Store illisible ou une mise en quarantaine suspend la
réception. La remise en place contrôlée du registre courant a conservé le
curseur en recette. La restauration manuelle d’un ancien registre privé
est non prise en charge. Une
réinitialisation légitime exige de nouvelles autorisations et de nouveaux
flux. Un arrêt de Core entre l’écriture durable et l’impulsion peut perdre
cette impulsion. Au retour du service, la déduplication empêche son rejeu.
Une livraison exactement une fois ne peut pas être garantie.

## Entité et reprise Android

L’entité globale garde un identifiant unique basé sur l’entrée. Son état
initial après chargement est `unknown`. Son état natif horodate la
publication HA et `occurred_at` indique l’heure du fait Android.
`delivery` vaut `normal` ou `late`. Sont exposés les champs métier validés,
`installation_id` et `event_id`. L’identifiant d’association, le flux, le
curseur, la signature et les secrets ne figurent pas dans les attributs.

Dans l’éditeur d’automatisation, choisir l’entité Horéveil, **Un événement
a été reçu** (`event.received`), le type **Arrêt volontaire** et l’action voulue. Les dix libellés
français et anglais utilisent les traductions de l’attribut `event_type`.
[Déclencheur natif Home Assistant](https://www.home-assistant.io/triggers/event.received/)

L’émetteur Android filtre les familles et les sélections autorisées avant
la mise en file, puis vérifie encore l’autorisation avant l’envoi. Les
rappels et sauts utilisent la sélection des sonneries. Les changements de
mode ont leur propre sélection de catégories. Les noms et le mode
applicable se partagent selon leurs réglages. La file est chiffrée, bornée
et liée à la génération de consentement. Le retrait du consentement, la
révocation ou le changement de flux invalident les messages concernés.
Les faits survenus avant le premier déverrouillage restent locaux.
WorkManager sert de repli pour les reprises. Une attente réseau ou
d’ordonnancement peut dépasser l’échéance utile. [Guide utilisateur](GUIDE_EVENEMENTS_TEMPS_REEL.md)

## Suivi de qualification de 0.5.0-beta.1

| Périmètre | Résultats réutilisés pour la préversion |
| --- | --- |
| Récepteur Home Assistant | Révision applicative `26b5e08`. 95 tests Python 3.14 et deux revues indépendantes sur la persistance, les autorisations, le rejeu et l’isolation. L’éditeur graphique a allumé une lumière virtuelle sur Core 2026.10.0 et 2026.11.2. La recette couvre les doublons, le rechargement, le redémarrage et le registre illisible. HTTPS direct et Nginx avec l’include standard NPM ont exercé la réception et les chemins historiques. |
| Émetteur temps réel | Les lots 0.5.0.C et 0.5.0.D ont exercé les dix types sur les émulateurs API 26 et 37 avec Core 2026.11.2 isolé. Ces résultats qualifient les révisions testées de ces lots. Le lot 0.5.0.C a également envoyé le calendrier signé depuis les deux API vers la stable Home Assistant 0.4.0. |
| Correctif audio Android 8 | À la révision `3dd969964691`, 55 tests JVM et sept scénarios instrumentés sur chaque API 26 et 37 ont réussi. L’audit indépendant a confirmé la correction du P1. La révision de suivi `4805a6f` ajoute le compte rendu. |
| APK candidat | APK Android 2.7.4 build 2, révision embarquée `3dd969964691`. La recette physique complète du dernier APK reste à faire. La décision de pilotage la rend non bloquante pour la préparation de cette bêta. |
| Limites de qualification | Le Doze prolongé et le Direct Boot réel restent à qualifier. Le contrôle instrumenté du parcours avant déverrouillage utilise une simulation. La qualification du conteneur NPM complet reste ouverte. |

[Notes de version et limites](RELEASE_0.5.0-beta.1.md)

### Contrôles de préparation

Les 52 tests ciblés du récepteur d’événements, du profil signé et du
calendrier passent sous Python 3.14. Le manifeste déclare
`0.5.0-beta.1` et HACS conserve Home Assistant `2026.10.0` comme
version minimale. La comparaison avec `26b5e08` limite le diff applicatif
au champ de version. L’empreinte du fichier APK candidat correspond au
rapport Android 0.5.0.F.
