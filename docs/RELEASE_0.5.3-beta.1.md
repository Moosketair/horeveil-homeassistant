# Horéveil Home Assistant 0.5.3-beta.1

Cette préversion ajoute huit déclencheurs et deux conditions dans l’éditeur graphique Home Assistant. Elle demande Home Assistant Core 2026.10.0 ou ultérieur.

- Les quatre déclencheurs prévisionnels utilisent l’heure cible ou le premier son prévu. Les quatre déclencheurs réels suivent le début sonore, l’arrêt volontaire, le report confirmé ou la fin du compte à rebours de sieste.
- Le contrat signé v2 peut maintenir une action après la cible lorsque la projection a déjà retiré l’occurrence. Un saut, une annulation, un déplacement ou un retrait de partage neutralise l’ancienne échéance. Le rattrapage d’une échéance connue se règle jusqu’à 24 heures.
- Une prévision v2 vide peut établir l’absence de réveil quand tous les téléphones et périmètres demandés couvrent toute la fenêtre. La condition inclut les réveils sans catégorie lorsque ce partage est autorisé.
- Les anciens Android continuent à envoyer les projections v1. Le différé v1 dépend de la présence de l’occurrence dans la dernière projection valide. La condition négative v1 se limite à une catégorie explicitement partagée et à la borne prudente de 24 heures après génération.

Dans l’éditeur natif, choisissez l’appareil du téléphone ou de la catégorie, puis filtrez par réveil et par mode. Le réveil se sélectionne par son nom. Les décalages vont de 0 à 24 heures à la seconde près. Une tolérance vide ou nulle ignore les échéances manquées. Une tolérance positive autorise le rattrapage d’une échéance connue et encore valable.

Home Assistant planifie les actions prévisionnelles pendant la veille du téléphone tant que la projection signée reste valide. La condition positive exige une occurrence correspondante. La condition négative exige la couverture de toute la fenêtre. Une projection absente, expirée ou insuffisante ne permet pas de confirmer l’absence.

Le calendrier global historique coexiste avec les calendriers par catégorie. Dans la vue Calendrier Home Assistant, sélectionnez uniquement les calendriers souhaités pour éviter les doublons visuels.

La recette physique du nouvel APK avec la bêta précédente a réussi. La recette Galaxy S25+ des nouveaux déclencheurs et conditions avec 0.5.3-beta.1 reste à effectuer.

[Guide des déclencheurs et conditions](DECLENCHEURS_AVANCES.md) · [Qualification du contrat v2](MACRO_LOT_02_QUALIFICATION_V2.md) · [English release notes](RELEASE_0.5.3-beta.1.en.md)
