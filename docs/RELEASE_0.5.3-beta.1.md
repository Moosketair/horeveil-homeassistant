# Horéveil Home Assistant 0.5.3-beta.1

Cette préversion ajoute huit déclencheurs et deux conditions dans l’éditeur graphique Home Assistant. Elle demande Home Assistant Core 2026.10.0 ou ultérieur.

- Les quatre déclencheurs prévisionnels utilisent l’heure cible ou le premier son prévu. Les quatre déclencheurs réels suivent le début sonore, l’arrêt volontaire, le report confirmé ou la fin du compte à rebours de sieste.
- Le contrat signé v2 peut maintenir une action après la cible lorsque la projection a déjà retiré l’occurrence. Un saut, une annulation, un déplacement ou un retrait de partage neutralise l’ancienne échéance. Le rattrapage d’une échéance connue se règle jusqu’à 24 heures.
- Une prévision v2 vide peut établir l’absence de réveil quand tous les téléphones et périmètres demandés couvrent toute la fenêtre. La condition inclut les réveils sans catégorie lorsque ce partage est autorisé.
- Les anciens Android continuent à envoyer les projections v1. Le différé v1 dépend de la présence de l’occurrence dans la dernière projection valide. La condition négative v1 se limite à une catégorie explicitement partagée et à la borne prudente de 24 heures après génération.

[Guide des déclencheurs et conditions](DECLENCHEURS_AVANCES.md) · [Qualification du contrat v2](MACRO_LOT_02_QUALIFICATION_V2.md) · [English release notes](RELEASE_0.5.3-beta.1.en.md)
