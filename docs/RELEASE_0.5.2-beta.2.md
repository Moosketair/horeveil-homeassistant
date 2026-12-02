# Horéveil Home Assistant 0.5.2-beta.2

[English](RELEASE_0.5.2-beta.2.en.md)

Cette préversion requiert **Home Assistant 2026.10.0 ou ultérieur**. Les entités d’état utilisent un APK Horéveil compatible avec `horeveil_state` v1, dont le Debug Android **2.7.4 build 2**, révision `4c2087459586`, du lot 01.S.

## Corrections

- **Mode sélectionné** affiche **Aucun** quand la dernière configuration confirmée de la catégorie ne contient aucune sélection. La valeur `none` reste utilisable dans les automatisations. Une sélection conserve son UUID et, si le partage des noms est actif, son nom personnalisé dans `mode_name`. Le filtrage par mode et la disponibilité de la configuration ont leurs propres états.
- **Prochaine fin d’absence** indique la première échéance parmi les absences actuellement actives. Lorsque deux absences se chevauchent, cette échéance peut passer alors qu’une autre absence reste active. La date correspond à la fin exclusive de la période civile dans le fuseau du téléphone. Le capteur de prochaine absence indique le début d’une période future.

Pour une mise à jour, conservez l’entrée Horéveil, l’association et les automatisations existantes. Les deux capteurs conservent leurs identifiants et leurs valeurs d’état. [Configuration et nouveautés introduites dans la bêta 1](RELEASE_0.5.2-beta.1.md) · [Guide d’utilisation](GUIDE_EVENEMENTS_TEMPS_REEL.md#lire-le-mode-sélectionné-et-les-absences)
