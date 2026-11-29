# Horéveil pour Home Assistant 0.5.0-beta.1

Cette préversion reçoit les événements en temps réel via l’association HTTPS signée. Elle requiert Home Assistant **2026.10.0 ou ultérieur** et un APK Android compatible avec `horeveil_event` v1. Le candidat Android qualifié sur émulateurs est **2.7.4 build 2**, révision embarquée **`3dd969964691`**. La révision permet de distinguer ce candidat des autres APK portant le même numéro.

| Événement disponible | Transition |
| --- | --- |
| Début de sonnerie normale | Début confirmé du son d’un réveil. |
| Début du réveil progressif | Début confirmé du son avec progression. |
| Arrêt volontaire | Arrêt demandé par l’utilisateur après un début sonore confirmé. |
| Report | Report de sonnerie effectivement réarmé. |
| Rappel avant réveil | Rappel soumis au système Android. |
| Saut volontaire | Saut d’une occurrence confirmé. |
| Début de sieste | Armement de la sieste confirmé. |
| Fin du temps de sieste | Échéance du temps de repos confirmée. |
| Annulation de sieste | Annulation d’un compte à rebours encore en cours. |
| Changement de mode | Changement de sélection confirmé. |

Le panneau autorise la réception par téléphone vers une entrée Horéveil. L’entité globale de cette entrée propose les types dans le déclencheur graphique **Un événement a été reçu**. Le partage des événements démarre désactivé et se règle indépendamment du calendrier. Le calendrier signé, le webhook local, les associations et les capteurs de la 0.4.0 restent disponibles. **Arrêt volontaire** indique une action sur la sonnerie. Le lever de la personne reste inconnu.

## Limites connues

- Un événement peut expirer pendant une coupure réseau ou avant qu’Android et WorkManager puissent reprendre son envoi. Jusqu’à 30 secondes incluses, la réception peut déclencher normalement. Au-delà de 30 et jusqu’à 120 secondes incluses, elle exige l’option tardive. Après 120 secondes, elle expire. Un rappel ou un report peut expirer plus tôt à son échéance.
- Après un redémarrage Android, les événements survenus avant le premier déverrouillage restent locaux. Les restrictions d’arrière-plan et de batterie peuvent retarder la reprise. La qualification du Doze prolongé et du Direct Boot réel reste ouverte.
- L’entité d’événements est globale par entrée. Les entités individuelles par catégorie et le pilotage de l’application depuis Home Assistant restent hors de cette préversion.
- La restauration manuelle d’un ancien registre privé de déduplication est non prise en charge. Un incident de stockage suspend les impulsions tant que le registre reste invérifiable.
- Le correctif audio Android 8 a été validé sur émulateurs et revu indépendamment. La recette physique complète du dernier APK reste à faire. La décision de préparation de la bêta la rend non bloquante.

[Installation, activation et exemple de lumière](GUIDE_EVENEMENTS_TEMPS_REEL.md) · [Contrat et suivi de qualification](EVENEMENTS_TEMPS_REEL.md)
