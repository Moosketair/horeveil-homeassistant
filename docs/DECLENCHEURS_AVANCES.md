# Déclencheurs et conditions Horéveil

Dans l’éditeur d’automatisation Home Assistant, ajoutez un déclencheur ou une condition de type **Appareil**. Sélectionnez le téléphone Horéveil ou son appareil de catégorie. Donnez les filtres par réveil et mode voulus, puis choisissez l’action. L’appareil de catégorie limite les choix à cette catégorie. Sur le téléphone, les filtres se cumulent. Un changement de nom conserve l’identité de la règle.

| Déclencheur | Heure utilisée |
| --- | --- |
| Avant l’heure cible prévue du réveil | Cible annoncée moins le décalage. |
| Avant le premier son prévu | Premier son annoncé moins le décalage. |
| À l’heure cible prévue du réveil | Cible annoncée. |
| Après l’heure cible prévue du réveil | Cible annoncée plus le décalage. |
| Après le début réel de la sonnerie | Début sonore confirmé par Android. |
| Après l’arrêt volontaire du réveil | Arrêt confirmé par Android. |
| Après un report confirmé | Réarmement du report confirmé par Android. |
| Après la fin du compte à rebours de sieste | Fin du compte à rebours confirmée par Android. |

Le décalage est de 0 à 24 heures à la seconde près. Une tolérance vide ou nulle ignore les échéances manquées. Une tolérance positive, jusqu’à 24 heures, permet le rattrapage d’une échéance connue et toujours autorisée. Une prévision décrit un horaire et peut fonctionner pendant la veille du téléphone tant que la dernière projection reste valide.

Pour une cible à 04 h 00 et un premier son à 03 h 45, un chauffage réglé 30 minutes avant la cible part à 03 h 30. Un éclairage réglé 10 minutes avant le premier son part à 03 h 35.

## Continuité du différé

Un Android qui négocie `horeveil_state` v2 peut confirmer qu’une cible déjà armée par Home Assistant reste valable après sa disparition de la projection. Cela inclut un arrêt anticipé compatible avec la cible planifiée. Une annulation ou une preuve indéterminée neutralise ce différé. Un déplacement peut armer une nouvelle cible. Les éditions ordinaires après le passage confirmé conservent les filtres reconnus au moment de l’armement tant que les données nécessaires restent partagées. Le différé utilise l’heure prévue, même quand Android confirme que cette heure est passée.

Avec un Android v1, le différé reste lié à la présence de la ligne dans la dernière projection valide. Une nouvelle inscription d’automatisation ne récupère pas une ancienne cible passée depuis une référence v2 seule.

## Conditions par heure cible

- **Un réveil est prévu dans la durée indiquée** utilise une occurrence future visible correspondant aux filtres.
- **Aucun réveil n’est prévu dans la durée indiquée** exige une preuve de couverture de toute la fenêtre. Un résultat vide v2 suffit quand chaque source demandée est explicitement complète. Pour un choix global, chaque téléphone autorisé concerné doit contribuer sa couverture. **Sans catégorie** exige le partage correspondant côté Android. Un filtre de mode exige que la configuration du mode soit disponible sur les sources utiles.

Une projection absente, périmée ou partielle laisse la condition négative fausse. Un crescendo déjà entamé peut retarder le début de la couverture en heure cible. Avec un Android v1, la preuve d’absence reste limitée à une catégorie explicitement partagée et à la borne prudente de 24 heures après génération.

[Guide en anglais](ADVANCED_AUTOMATIONS.en.md) · [Qualification du contrat v2](MACRO_LOT_02_QUALIFICATION_V2.md)
