# Diagnostics Horéveil dans Home Assistant

[English guide](DIAGNOSTICS.en.md)

Le journal technique fonctionne dès le démarrage de l’intégration. Les observations proviennent des messages reçus, des données vérifiées et des décisions du planificateur local. Les téléphones en veille continuent à être représentés par les dernières observations datées. La prochaine communication, la joignabilité instantanée et les erreurs restées sur Android sont inconnues côté Home Assistant.

## Consulter et télécharger

1. Connectez-vous avec un compte administrateur.
2. Ouvrez **Paramètres → Appareils et services → Horéveil**.
3. Dans le menu **⋮** de l’entrée de réception concernée, choisissez **Télécharger les diagnostics**. Ouvrez le fichier JSON téléchargé et consultez la section `data`.

Les capteurs de diagnostic de l’intégration affichent les dernières réceptions de calendrier et d’états, leur fraîcheur ou leur fin de validité, et le nombre d’échéances avancées actuellement armées. L’entité **Événements Horéveil** conserve sa présentation existante. Sa date correspond à la dernière publication native observée pendant la session. Le panneau Horéveil présente la dernière version de l’application transmise par chaque téléphone qui a fourni ses métadonnées.

Dans le rapport, **dernière tentative observée** désigne un message arrivé jusqu’au récepteur. **Dernier succès observé** désigne un résultat favorable produit par Home Assistant. Un acquittement produit peut avoir été perdu sur le trajet du retour. **Projection confirmée** utilise l’heure de réception de la révision persistée. Un doublon peut donc dater une communication plus récente sans déplacer l’heure de la projection confirmée.

Les capacités annoncées au dernier statut signé et les versions de schéma effectivement reçues sont affichées séparément. La présence d’une capacité dans la réponse du serveur indique ce que le serveur propose. Elle ne confirme pas que la version Android connaît cette extension. Une prévision peut être valide, expirée, en attente du début de sa couverture, non partagée ou de couverture inconnue. Sans projection reçue, le rapport indique une disponibilité inconnue.

Les lignes d’événement distinguent **reçu**, **acquitté** et **publié**. L’état **remis** d’un déclenchement avancé indique que le moteur Horéveil a appelé le déclencheur de Home Assistant. Le résultat des actions se consulte dans les traces de l’automatisation. Les annulations dont la cause précise n’est plus observable portent un motif indéterminé.

## Contenu et confidentialité

Le rapport contient des heures, des codes de résultat, des types d’événements, des versions et des portées techniques. Il peut inclure le statut HTTP, la révision, la génération de consentement, le numéro de séquence, l’heure de référence d’une échéance, son décalage et un compteur. Les sources reçoivent des alias propres à chaque rapport. Les erreurs avant authentification sont signalées au niveau de l’instance sans attribution à un téléphone.

Les noms, libellés, identifiants complets, corps signés, empreintes de ces corps, clés, jetons, URL et détails d’absence sont écartés des données de diagnostic Horéveil. Le fichier téléchargé depuis Home Assistant contient aussi l’enveloppe standard générée par Core. Vérifiez le fichier complet avant tout partage. Le stockage des noms explicitement partagés dans Recorder suit la configuration de Recorder.

Le journal local est limité au total à **5 Mo** et à **sept jours glissants**. Il garde au plus **4 096 lignes**. Il regroupe les répétitions identiques sur de courtes fenêtres. La limite de nombre de lignes peut faire disparaître certaines observations avant sept jours. Le nettoyage est automatique tant que Core fonctionne et reprend à son démarrage. Les écritures sont différées et groupées. Une extinction brutale peut perdre les dernières observations en mémoire. La consultation, le nettoyage et l’écriture du journal utilisent le stockage local.

Pour rapprocher une observation d’Android et de Home Assistant, utilisez le type et les heures UTC lors d’un essai isolé. Le journal Android attribue ses propres alias et ne fournit pas de clé commune de corrélation exacte avec le numéro de séquence Home Assistant.

## Effacer

Dans **Outils de développement → Actions**, sélectionnez **Effacer le journal de diagnostic** (`horeveil.clear_diagnostic_journal`) et exécutez l’action sous votre compte administrateur. Elle efface les observations techniques de toutes les entrées Horéveil de l’instance. Les nouvelles observations sont à nouveau enregistrées dès leur réception. Les projections, associations, consentements, acquittements, échéances et registres de déduplication restent dans leurs stockages fonctionnels.
