# Horéveil Home Assistant 0.5.4-beta.2

Préversion du lot 03.S. Home Assistant Core 2026.10.0 minimum.

## Corrections

- Les déclencheurs temporels et les conditions avancées proposent les réveils partagés même lorsqu’ils sont désactivés ou dépourvus d’occurrence. Une prévision valide et vide permet aussi de configurer ces règles.
- Les identifiants et les références enregistrées sont conservés. Une référence retirée s’affiche comme « Indisponible ». Une condition négative ne peut réussir que si ses références explicites restent disponibles et que la prévision couvre toute la fenêtre.
- Les choix respectent les consentements du téléphone et les périmètres de partage. Sans occurrence, un réveil doit figurer dans le catalogue autorisé et appartenir au périmètre des prévisions. Pour les réveils sans catégorie, l’ajout depuis le catalogue exige que la prévision v2 déclare explicitement cette source.

La sélection d’un réveil désactivé ne crée aucune occurrence ni aucun déclenchement. Le moteur de programmation est inchangé. Aucun nouvel APK ni aucune migration Android ne sont nécessaires.

## Journal et recette

Le compteur `handed_off` agrège les observations identiques sur cinq minutes. Le banc n’a reproduit aucune duplication anormale. L’origine exacte des deux remises observées en recette physique reste indéterminée. La trace d’automatisation permet de vérifier l’exécution des actions après la remise à Home Assistant.

Pour la recette ciblée, sélectionner un réveil désactivé dans une règle à 60 secondes d’avance et dans les deux conditions. Activer ensuite le réveil et vérifier une remise unique et l’action dans la trace, avec la même règle. Après retrait des partages applicables, vérifier que les nouveaux choix excluent le réveil et que la règle conserve la référence « Indisponible ».
