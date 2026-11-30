# Horéveil · Catalogue signé v1 côté Home Assistant

Contrat du lot 0.5.1.C. Le calendrier signé, le webhook local et [le format événementiel historique](EVENEMENTS_TEMPS_REEL.md) restent des voies distinctes. La [proposition du lot B](CATALOGUE_EVENEMENTS_V1_PROPOSITION.md) conserve le détail des points de capture Android.

## Transport et découverte

Utiliser `POST /api/horeveil/direct/v1/catalog` et le tag `horeveil-catalog-v1`, avec le profil HTTPS signé P-256 déjà utilisé par les événements. La signature couvre la méthode `POST`, la cible canonique exacte (sans paramètres), `Content-Type`, `Content-Digest` et `Horeveil-Server-Id`. Le client renouvelle le nonce et la signature à chaque tentative. Le corps reste identique à l’octet près pour une même révision. Refuser les redirections. Le serveur résout l’association authentifiée et sa destination événementielle active. Le catalogue et la destination calendrier sont indépendants. Le catalogue a une fenêtre d’ingress séparée et utilise au plus les seuils de 24 nonces actifs par association et 2 048 au total dans le registre commun, en retrait par rapport aux seuils des événements et des autres opérations signées.

La réponse du `POST /api/horeveil/direct/v1/status` signé, pour une association active, expose `Horeveil-Catalog: 1` et `Horeveil-Event-Extensions: catalog-consent-1, active-mode-1`. `Horeveil-Event-Stream-Id` identifie le flux autorisé. `Horeveil-Catalog-Status` vaut `disabled` en l’absence d’autorisation événementielle, `legacy` pour un flux resté au profil v1 d’origine, `available` ou `inactive` pour un instantané acquitté, `missing` quand seul le corps du catalogue doit être restauré, ou `unavailable` pour un état invérifiable ou une écriture interrompue. Le registre des flux fournit, quand il est lisible, les en-têtes `Horeveil-Catalog-Revision`, `Horeveil-Catalog-Digest` et `Horeveil-Consent-Generation`. Sur `unavailable`, ces valeurs peuvent précéder une écriture interrompue. La publication d’un instantané valide négocie le profil pour le flux autorisé.

## Corps et acquittements

Enveloppe exacte UTF-8 `application/json`, 262 144 octets maximum, sans compression, sans clés dupliquées. Les entiers `revision` et `consent_generation` vont de 1 à 9 223 372 036 854 775 807. Les UUID sont canoniques, en minuscules et non nuls. Le corps contient `event`, `schema_version`, `installation_id`, `stream_id`, `revision`, `consent_generation`, les booléens `catalog_enabled`, `share_names`, `share_modes`, et les listes `families`, `categories`, `alarms`, `modes`.

- `families` utilise `ringing`, `alarm_actions` (rappels et sauts), `naps`, `mode_changes`, au plus une fois chacune. Android filtre également les consentements par élément et par famille avant la transmission.
- Les entrées `categories` acceptent `id` et `label` facultatif. Les `alarms` acceptent aussi `category_id` et `assigned_mode_id` facultatifs. Les `modes` exigent `id` et `category_id` et acceptent un `label` facultatif. Le maximum cumulé est de 1 024 objets et leurs IDs sont uniques dans le corps. Les 10 catégories et 100 réveils de la recette graphique constituent un exemple de dimensionnement.
- Les libellés facultatifs sont imprimables, non blancs et limités à 128 octets UTF-8. `share_names: false` interdit ces champs. `share_modes: false` interdit les objets mode et les rattachements à un mode. Toutes les références doivent exister dans le même instantané. Le mode rattaché à un réveil appartient à sa catégorie.
- Trois listes vides remplacent l’inventaire précédent. `catalog_enabled: false` exige trois listes vides. Le flux négocié peut continuer à recevoir les événements globaux des familles consenties. Le serveur applique les consentements de noms et de modes au corps événementiel. Sans inventaire, le champ avancé `active_mode_id` est refusé. Les anciens champs v1 restent utilisables selon les consentements signés.

Exemple fictif d’un catalogue actif avec un réveil sans rattachement à un mode.

```json
{
  "event": "horeveil_catalog",
  "schema_version": 1,
  "installation_id": "00000000-0000-4000-8000-000000000001",
  "stream_id": "00000000-0000-4000-8000-000000000002",
  "revision": 1,
  "consent_generation": 1,
  "catalog_enabled": true,
  "share_names": true,
  "share_modes": true,
  "families": ["ringing"],
  "categories": [{"id": "00000000-0000-4000-8000-000000000003", "label": "Travail"}],
  "alarms": [{"id": "00000000-0000-4000-8000-000000000004", "category_id": "00000000-0000-4000-8000-000000000003"}],
  "modes": [{"id": "00000000-0000-4000-8000-000000000005", "category_id": "00000000-0000-4000-8000-000000000003", "label": "Nuit"}]
}
```

Acquittement fictif. `digest` est en pratique le SHA-256 hexadécimal minuscule des octets exacts reçus.

```json
{"result":"accepted","revision":1,"consent_generation":1,"digest":"0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"}
```

| HTTP | Décision |
| --- | --- |
| `200` | `accepted` en cas de nouvelle révision, `duplicate` pour une réémission identique, `restored` pour la reconstruction du contenu épinglé. Les trois incluent la révision, la génération et le digest. |
| `400`, `413` | Requête ou contrat invalide, corps trop grand. Le dernier catalogue valide reste en place. |
| `401`, `403` | Signature ou association invalide, installation étrangère ou destination événementielle désactivée. |
| `408`, `422` | Lecture du corps hors délai ou horloge hors fenêtre de signature. |
| `409` | `stream_mismatch`, `catalog_stream_mismatch`, `catalog_revision_old`, `catalog_revision_conflict`, `consent_generation_old` ou `consent_generation_required`. Relire le statut avec une nouvelle signature. |
| `429`, `503` | Limite d’ingress ou stockage temporairement indisponible. Réessayer avec la même révision si elle est toujours pertinente et un nouveau nonce. |

La génération reste stable pour un simple renommage ou pour la modification de `assigned_mode_id` au sein de la même catégorie. Toute variation de l’activation, des consentements, des familles, des objets autorisés ou de leur catégorie parente demande une génération supérieure. Un réveil déplacé entre catégories peut encore être traité suivant son ancienne génération tant qu’elle reste acquittée. Après acquittement de la nouvelle génération, les faits de l’ancienne sont refusés. Une modification du mode de rattachement dans la même catégorie laisse le fait valide dans son contexte d’origine, tant que ses IDs restent autorisés.

## Événements du flux négocié

Ajouter `consent_generation` à l’enveloppe `horeveil_event` v1 uniquement après négociation. Elle est obligatoire sur ce flux et doit égaler le point de contrôle actif avant toute mise à jour du curseur. `409 catalog_pending` signifie que la génération supérieure attend son catalogue. `409 consent_generation_old` et `409 consent_generation_required` sont terminaux pour le corps transmis. Une requête ayant une identité, un rattachement ou une famille hors autorisation vaut `403 event_outside_consent`. Ces décisions ne consomment pas une séquence événementielle. Le nonce de signature suit les règles de rejeu existantes.

Pour les six types de réveils, joindre facultativement `active_mode_id` avec `category_id`. Il désigne le mode réellement actif de cette catégorie à l’instant du fait, même si le réveil n’a pas de mode rattaché. HA vérifie son appartenance au catalogue de la source. `mode_id` garde son sens historique pour le mode de rattachement et désigne toujours le nouveau mode pour `mode_changed`. `previous_mode_id`, quand présent, doit encore être autorisé dans la même catégorie. Omettre le contexte manquant, suspendu ou retiré. Un filtre actif ne s’appuie jamais sur un état courant ou sur `mode_id` pour remplacer `active_mode_id`.

Exemple d’un arrêt volontaire sur le flux de l’exemple précédent. Le réveil est sans rattachement et sa catégorie est en mode Nuit. La route reste `POST /api/horeveil/direct/v1/events` et le tag reste `horeveil-events-v1`.

```json
{
  "event": "horeveil_event",
  "schema_version": 1,
  "installation_id": "00000000-0000-4000-8000-000000000001",
  "stream_id": "00000000-0000-4000-8000-000000000002",
  "sequence": 19,
  "event_id": "00000000-0000-4000-8000-000000000010",
  "event_type": "alarm_dismissed",
  "consent_generation": 1,
  "category_id": "00000000-0000-4000-8000-000000000003",
  "alarm_id": "00000000-0000-4000-8000-000000000004",
  "active_mode_id": "00000000-0000-4000-8000-000000000005",
  "occurrence_id": "00000000-0000-4000-8000-000000000004/2026-11-30",
  "episode_id": "00000000-0000-4000-8000-000000000009",
  "action_origin": "user",
  "occurred_at": "2026-11-30T06:06:28Z",
  "sound_started_at": "2026-11-30T06:06:00Z"
}
```

La fraîcheur reste 30 secondes normalement et jusqu’à 120 secondes si l’option HA est activée. Les échéances de rappel et de report restent prioritaires. Le récepteur consomme l’événement dans son registre durable avant une seule distribution interne. L’entité globale et l’entité de catégorie portent le même fait. Plusieurs déclencheurs volontairement superposés peuvent exécuter plusieurs fois la même règle.

## Autorisation, reprise et confidentialité

Le verrou du registre des associations ordonne signature, nonce, catalogue, autorisation, curseur et publication avec le retrait côté HA. La réception d’un catalogue écrit d’abord un point de contrôle dans un fichier de protection par association, puis le corps dans un second fichier et le point de contrôle dans le registre événementiel. Le point de contrôle contient la révision, la génération, le digest et l’empreinte du périmètre. Une divergence bloque la publication et neutralise la projection visible. Une réémission authentifiée de la révision interrompue peut achever l’écriture. Lorsque seul le corps a disparu, la même révision aux mêmes octets peut le reconstruire. La perte du fichier de protection bloque le flux négocié et peut nécessiter la désactivation puis la réactivation de sa destination dans HA.

Pour les flux négociés, le fichier de protection conserve aussi le curseur de déduplication et l’empreinte du dernier curseur remplacé. Un écart correspondant exactement à cette dernière écriture permet de remettre le registre à jour sans republier le fait. Un écart plus ancien ou incohérent bloque la réception. La restauration manuelle cohérente de plusieurs fichiers `.cache` anciens reste hors contrat. Ces fichiers sont exclus des sauvegardes HA. Un changement de destination ou une réactivation crée un flux distinct. Les anciennes valeurs d’automatisation restent liées à l’ancien flux. L’acceptation précédente d’un fait autorise sa publication avant l’acquittement de la révocation. Une règle déjà lancée peut continuer à s’exécuter dans HA.

Sur retrait confirmé, les choix et appareils neutralisés gardent des références techniques stables. Les noms autorisés pour la présentation viennent de la révision courante. L’intégration efface les attributs du dernier fait de la source au changement de catalogue, à la révocation ou au déchargement, sans impulsion `event.received`. Une révocation HA coupe immédiatement l’accès signé, même si une erreur de disque laisse le nettoyage en attente. Dans ce cas, la réponse administrative porte `event_cleanup_pending: true` et le prochain démarrage retente le nettoyage. La récupération ou la révocation efface aussi les anciennes copies du catalogue mises en quarantaine par HA. Les copies historiques dans Recorder, les traces, le cache natif de restauration et les sauvegardes ont leurs propres politiques. Les capacités de l’éditeur sont visibles à un compte HA authentifié non administrateur.

## Émetteur Android 0.5.1.D

1. Découvrir le profil par le statut signé. En l’absence de `Horeveil-Catalog: 1`, limiter l’envoi v1 strict aux flux qui n’ont encore jamais acquitté le catalogue. Si la capacité disparaît pour un flux négocié, suspendre ce flux et attendre son rétablissement ou une réinitialisation explicite dans HA. Pour chaque `stream_id` activé, persister le profil négocié, les compteurs et les octets de la dernière révision locale.
2. Construire l’instantané depuis un état Room cohérent après activation explicite, édition, mutation des consentements, reconnexion ou constat d’un catalogue manquant. Garder l’identité des réveils désactivés et la sélection des éléments autorisés. Calculer l’empreinte hors révision pour coalescer les envois équivalents. Adopter l’instantané durablement acquitté avant d’expédier des faits de sa génération.
3. Capturer le mode actif avec le fait, hors appel réseau et hors lecture bloquante sur le moteur. Appliquer les instants de capture décrits dans la proposition B. Un réveil sans rattachement peut porter la catégorie et son mode actif. Omettre le champ en cas de changement concurrent qui rend le contexte incertain. Les reprises conservent les IDs, la date du fait et la génération de consentement.
4. Après retrait, purger la file locale concernée, puis envoyer la nouvelle génération. Afficher le retrait en attente tant que HA n’a pas confirmé le point de contrôle. Une coupure avant acquittement laisse possible l’arrivée d’un corps déjà parti. Continuer les autres envois seulement selon le profil et la génération signés de la source. Une génération acquittée reste obligatoire même si le catalogue de présentation est désactivé.
5. Après perte de l’acquittement ou sur `missing`, renvoyer les octets persistés avec un nonce neuf. Sur `unavailable`, tenter de reprendre la dernière révision locale préparée sans revenir au profil v1. Sur `409`, relire le statut, abandonner les corps devenus obsolètes et reprendre l’instantané courant si sa génération est toujours autorisée. Sur changement de `stream_id`, abandonner les corps de l’ancien flux, initialiser les compteurs du nouveau et publier un instantané complet. Conserver les identifiants Room des mêmes objets à travers les changements de noms et attribuer un nouvel ID à toute création homonyme.
