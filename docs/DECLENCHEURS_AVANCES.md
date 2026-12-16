# Déclencheurs et conditions Horéveil

Dans l’éditeur d’automatisation Home Assistant, ajoutez un déclencheur ou une condition de type **Appareil**. Sélectionnez le téléphone Horéveil ou son appareil de catégorie. L’appareil de catégorie limite les choix à cette catégorie dès l’ouverture. Les règles enregistrées gardent leur type de déclencheur. Si vous changez d’appareil dans une règle, vérifiez le type proposé par l’éditeur.

Sur le téléphone, les filtres se cumulent et les listes indiquent la catégorie quand plusieurs sont proposées. Après une modification de la catégorie sur cet appareil, enregistrez puis rouvrez la règle pour actualiser ces listes. Une référence incompatible ou indisponible reste enregistrée pour que vous puissiez corriger la règle. Un changement de nom conserve l’identité de la règle.

| Déclencheur | Heure utilisée |
| --- | --- |
| Avant l’heure cible prévue du réveil | Cible annoncée moins le décalage. |
| Avant le premier son prévu du réveil | Premier son annoncé moins le décalage. |
| À l’heure cible prévue du réveil | Cible annoncée. |
| Après l’heure cible prévue du réveil | Cible annoncée plus le décalage. |
| Quand un réveil commence à sonner | Début réel confirmé par Android, en sonnerie normale ou progressive. |
| Quand un réveil normal commence à sonner | Début réel d’une sonnerie normale uniquement. |
| Quand un réveil progressif commence à sonner | Début réel d’une sonnerie progressive uniquement. |
| Après l’arrêt volontaire du réveil, avec décalage facultatif | Arrêt confirmé par Android. |
| Après le report de la sonnerie, avec décalage facultatif | Réarmement du report confirmé par Android. |
| Après la fin du compte à rebours de sieste, avec décalage facultatif | Fin du compte à rebours confirmée par Android. |

Pour agir à la réception de n’importe quel début de sonnerie admissible, choisissez **Quand un réveil commence à sonner** et laissez le décalage à zéro. Chaque début admissible correspond aussi à l’un des deux déclencheurs spécifiques. Choisissez celui qui couvre votre intention pour éviter deux déclenchements dans la même règle. L’arrêt, le report et la fin de sieste ont chacun un déclencheur direct et une variante à décalage facultatif. Le rappel, le saut, le début ou l’annulation de sieste et le changement de mode ont leurs propres événements.

Le décalage est de 0 à 24 heures à la seconde près. Le rattrapage est désactivé si son champ est vide ou nul. Une durée positive, jusqu’à 24 heures, permet de reprendre une échéance connue et toujours autorisée. Elle ne prolonge pas le délai d’admission du signal Android. Les déclencheurs fondés sur une prévision utilisent un horaire annoncé et peuvent fonctionner pendant la veille du téléphone tant que la projection reste valide.

Pour une cible à 04 h 00 et un premier son à 03 h 45, un chauffage réglé 30 minutes avant la cible part à 03 h 30. Un éclairage réglé 10 minutes avant le premier son part à 03 h 35.

## Continuité du différé

Un Android qui négocie `horeveil_state` v2 peut confirmer qu’une cible déjà armée par Home Assistant reste valable après sa disparition de la projection. Cela inclut un arrêt anticipé compatible avec la cible planifiée. Une annulation ou une preuve indéterminée neutralise ce différé. Un déplacement peut armer une nouvelle cible. Les éditions ordinaires après le passage confirmé conservent les filtres reconnus au moment de l’armement tant que les données nécessaires restent partagées. Le différé utilise l’heure prévue, même quand Android confirme que cette heure est passée.

Avec un Android v1, le différé reste lié à la présence de la ligne dans la dernière projection valide. Une nouvelle inscription d’automatisation ne récupère pas une ancienne cible passée depuis une référence v2 seule.

## Conditions par heure cible

- **Un réveil est prévu dans la période recherchée** utilise une occurrence future visible correspondant aux filtres.
- **La prévision confirme qu’aucun réveil n’est prévu dans la période** exige une preuve de couverture de toute la fenêtre. Un résultat vide v2 suffit quand chaque source demandée est explicitement complète. Pour un choix global, chaque téléphone autorisé concerné doit contribuer sa couverture. **Sans catégorie** exige le partage correspondant côté Android. Un filtre de mode exige que la configuration du mode soit disponible sur les sources utiles.

Une projection absente, périmée ou partielle laisse la condition négative fausse. Un crescendo déjà entamé peut retarder le début de la couverture en heure cible. Avec un Android v1, la preuve d’absence reste limitée à une catégorie explicitement partagée et à la borne prudente de 24 heures après génération.

Pour vérifier l’absence de réveil dans une catégorie, sélectionnez son appareil Horéveil. Sur l’appareil Téléphone, si vous combinez un réveil et un mode de catégories différentes sans préciser la catégorie, aucune occurrence ne correspond au couple. La condition négative peut alors réussir avec une prévision complète, même si le réveil est prévu dans sa propre catégorie.

Les réveils partagés qui figurent au catalogue restent sélectionnables même désactivés ou sans occurrence dans la fenêtre. Une référence retirée du partage ou hors de la portée visible peut apparaître comme **Indisponible**. Le libellé conserve la valeur enregistrée et n’affiche plus l’ancien nom.

[Guide en anglais](ADVANCED_AUTOMATIONS.en.md) · [Qualification du contrat v2](MACRO_LOT_02_QUALIFICATION_V2.md)
