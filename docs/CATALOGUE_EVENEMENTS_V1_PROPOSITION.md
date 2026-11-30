# Horéveil · Proposition `horeveil_catalog` v1

Statut proposé après le lot 0.5.1.B. Le contrat de production reste [horeveil_event v1](EVENEMENTS_TEMPS_REEL.md), avec un [calendrier indépendant](CALENDAR_SNAPSHOT_SCHEMA_V1.md). La maquette utilise un catalogue en mémoire et une annotation synthétique pour le mode actif.

## Transport et identité

- Proposer `POST /api/horeveil/direct/v1/catalog`, tag de signature `horeveil-catalog-v1`, même association directe P-256, même profil de couverture, origine stricte, rejet des redirections, nonces et quotas d’ingress bornés. Le serveur résout la paire active, l’entrée cible et le flux autorisé. Le corps ne fournit ni destination HA ni identifiant de paire.
- Le statut signé annonce `Horeveil-Catalog: 1` et `Horeveil-Event-Extensions: catalog-consent-1, active-mode-1` sur un serveur compatible. Pour le flux autorisé, il indique le profil accepté, la génération acquittée, la révision et l’état disponible ou manquant du catalogue. Une capacité disponible n’active pas le partage Android.
- L’identité de l’autorisation sur HA est l’association active et le `stream_id`. Les sélections de l’éditeur sont qualifiées par une clé opaque de source côté HA dans l’entrée cible. Les IDs filaires viennent de Room avec les mêmes conversions que les événements v1. Un nom n’intervient jamais dans l’identité. Une nouvelle association ou une réaffectation crée une nouvelle source pour les sélections. La reconnexion à la même affectation garde sa clé. Un nouveau flux réinitialise les compteurs du protocole, avec renégociation et retrait de l’ancien instantané.

## Enveloppe et règles de validation

| Champ | Règle proposée |
| --- | --- |
| `event`, `schema_version` | `horeveil_catalog`, entier `1`. |
| `installation_id`, `stream_id` | UUID canoniques, non nuls et conformes à la paire et à son flux actif. |
| `revision` | Entier JSON de 1 à 2⁶³ − 1, croissant pour le flux sur tout changement du contenu. |
| `consent_generation` | Entier sur la même plage, stable pendant les mises à jour ordinaires et incrémenté sur un changement du périmètre d’autorisation. |
| `catalog_enabled`, `share_names`, `share_modes` | Booléens explicites. L’activation catalogue, les vrais noms et les modes restent des choix séparés. |
| `families` | Familles autorisées par l’émetteur parmi `ringing`, `alarm_actions`, `naps`, `mode_changes`. |
| `categories` | Liste de `{id, label?}`. Inclut les catégories explicitement partagées, celles des événements de modes autorisés et les parents nécessaires aux réveils partagés. |
| `alarms` | Liste de `{id, category_id?, assigned_mode_id?, label?}`. Inclut les réveils autorisés désactivés ou sans occurrence future. |
| `modes` | Liste de `{id, category_id, label?}` bornée aux modes autorisés des catégories partagées. |

Le corps UTF-8 est proposé à 256 Kio maximum, avec un plafond de 1 024 objets au total, à confirmer avec les tests d’ingress. Refuser clés et IDs en double, références orphelines, types incorrects et relations mode/catégorie incohérentes. Champs étiquettes imprimables de 128 octets UTF-8 maximum, comme en v1 événementielle. Un corps inadmissible est rejeté en entier. L’identité d’un réveil supprimé reste distincte de celle d’un réveil créé ensuite avec le même libellé.

L’instantané est complet. Trois listes vides remplacent le contenu précédent. `catalog_enabled: false` exige les listes vides et termine le partage du catalogue. La réception globale continue pour les familles d’événements encore autorisées, avec la génération courante. `share_names: false` interdit les libellés. `share_modes: false` interdit les modes, le rattachement des réveils au mode et le contexte de mode dans les événements négociés. Le filtre **Tous** est une valeur explicite de l’éditeur, hors espace des IDs. Les alias utilisent un identifiant stable affichable des deux côtés, qualifié par le téléphone ou la catégorie si nécessaire et prolongé en cas de collision.

## Acquittement, retrait et reprise

1. Android observe les mutations utiles de Room et les consentements. Il regroupe les éditions, calcule une empreinte hors révision, puis persiste le dernier instantané filtré et son numéro. Un seul travail réseau par source envoie les octets stables, au démarrage après déverrouillage, au partage, à la reconnexion ou après une modification. Un redémarrage HA recharge d’abord la version durable. Au prochain statut signé, un catalogue manquant ou une révision plus ancienne déclenche une reprise sans polling permanent.
2. Sous le verrou de la paire et de l’autorisation du flux, HA compare révision et empreinte. Même numéro et mêmes octets donnent le même acquittement. Révision passée, même révision avec octets différents, ou génération inférieure sont rejetées. L’acquittement suit l’écriture durable du catalogue, de sa génération et du profil négocié. Les choix et la diffusion lisent la version acquittée. En cas d’échec de sauvegarde, la génération nouvelle reste en attente.
3. Un client négocié signe dans chaque corps événementiel une `consent_generation`. Sous le même verrou, HA contrôle son égalité avec la génération active **avant** la mise à jour du curseur et toute impulsion. Une génération future attend son catalogue, dans les délais de fraîcheur existants. Une génération dépassée est terminale. Une fois la première génération acquittée, le profil reste durablement obligatoire sur ce flux, y compris après un instantané vide, une panne ou un redémarrage. Une v1 sans génération ne redevient jamais admissible silencieusement sur ce flux. Un administrateur peut réinitialiser explicitement le flux pour revenir à un client ancien, après retrait des choix précédents.
4. Un ancien APK sur une association qui n’a jamais négocié ce profil garde la v1 et l’entité globale. Un APK nouveau face à un serveur qui n’annonce pas le catalogue garde le format v1 strict, sans nouveau champ. Aucun champ supplémentaire n’est envoyé en sondage à un ancien serveur. Protéger aussi les limites du registre de nonces et la capacité du statut et des événements en présence de tentatives de reprise du catalogue.
5. Si Android est hors ligne, le retrait bloque immédiatement ses nouveaux envois concernés et reste **en attente** jusqu’à l’acquittement. Un ancien corps déjà transmis peut encore arriver avant cet acquittement. HA peut désactiver immédiatement la réception dans son panneau. Après acquittement, les corps d’une génération antérieure sont refusés sans publication. Neutraliser les choix et les références conservées. Pour les entités contrôlées par Horéveil, retirer aussi les libellés révoqués des derniers attributs exposés, sans produire d’impulsion `event.received`. Revalider cette opération sur l’entité globale. Les copies historiques dans Recorder, traces et sauvegardes ont leur propre conservation.
6. Si le statut atteste le profil et sa génération mais indique un catalogue manquant, restaurer l’instantané par réémission de sa révision si son empreinte correspond au point de contrôle durable. Sans preuve de correspondance, demander une réconciliation explicite et une révision strictement supérieure. Si le point de contrôle du flux est invérifiable, suspendre le flux jusqu’à une réinitialisation autorisée. Un catalogue absent ne vaut ni consentement ni retour au profil ancien.

Un renommage ordinaire conserve le périmètre et les IDs. Les changements de portée et les déplacements d’un réveil entre catégories avancent la génération. Les filtres et les projections par catégorie comparent le contexte transporté dans le fait et contrôlent que les références appartiennent à la même catégorie dans cette génération. Le changement de génération ferme les anciens rattachements au moment de l’acquittement.

## Extension négociée `active_mode_id`

`mode_id` conserve sa signification v1. Pour un événement de réveil, il décrit le mode de rattachement qui s’applique. Pour `mode_changed`, il décrit le nouveau mode. La nouvelle clé facultative `active_mode_id` décrit le mode sélectionné et applicable à la **catégorie** au moment de la transition, même si le réveil n’a pas de rattachement. Elle exige `category_id`, un UUID filaire valide de cette catégorie et le consentement aux modes. Elle est omise quand la catégorie est désactivée, que les modes sont suspendus, qu’il n’y a aucun mode sélectionné, ou que le contexte n’a pu être capturé de manière fiable. Un filtre Mode actif requiert ce champ. `mode_changed` garde `mode_id` pour le filtre Nouveau mode.

| Fait Android | Instant de capture proposé |
| --- | --- |
| Début normal | Au démarrage audio confirmé de l’épisode. Figer le contexte avec le fait de début. |
| Début progressif | Au démarrage audio confirmé en progression. Même règle de capture que le début normal, avec le type réellement confirmé. |
| Arrêt volontaire | À la validation de l’arrêt pour l’épisode identifié. Le contexte peut différer de celui du démarrage. |
| Report | À la confirmation du réarmement effectif, pour l’épisode quitté. Le démarrage après report aura son propre contexte. |
| Rappel | À la première soumission réussie pour ce rappel. L’instantané préparé pour la soumission doit avoir une version de métadonnées encore valide. |
| Saut volontaire | Au saut de l’occurrence confirmé par l’opération Android. Garder le contexte testé lors de la mutation. |

Préparer un instantané immuable depuis Room sur la voie de métadonnées hors moteur. Le producteur associe au fait le contexte et sa version à l’instant confirmé. Pendant une mutation concurrente qui invalide ce contexte, omettre `active_mode_id` si aucune preuve cohérente n’est disponible. Une relecture après coup, le mode HA courant et une substitution par `mode_id` créeraient une attribution non démontrée. Les tests du prochain lot doivent croiser chaque transition avec un changement de mode et vérifier la conservation du contexte au retry. La maquette exerce la sémantique par un événement v1 signé annoté uniquement après réception, dans le harnais de test.
