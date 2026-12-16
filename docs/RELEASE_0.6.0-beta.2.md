# Horéveil Home Assistant 0.6.0-beta.2

Préversion pour Home Assistant Core 2026.10.0 ou ultérieur.

- Choisissez **Quand un réveil commence à sonner** pour réagir à une sonnerie
  normale ou progressive. À décalage nul, la règle part à la réception du signal
  Android admissible. Les deux déclencheurs spécifiques gardent leur portée.
- Les libellés distinguent l’heure cible prévue, le premier son prévu et
  l’événement de début réel, ainsi que l’arrêt volontaire, le report, le rappel,
  le saut, les événements de sieste et le changement de mode. Les déclencheurs
  différés indiquent le décalage facultatif.
- L’éditeur d’appareil indique la catégorie des choix quand plusieurs sont
  possibles. Lorsqu’une catégorie choisie est connue de l’éditeur, les listes
  de réveils et de modes sont limitées à cette portée. Les valeurs enregistrées
  hors de la catégorie ou devenues indisponibles restent éditables. Après un
  changement de catégorie, enregistrez puis rouvrez la règle pour actualiser les listes.
- L’aide précise quelles échéances le rattrapage peut reprendre et les
  conditions de couverture nécessaires pour prouver qu’aucun réveil n’est prévu
  dans le périmètre partagé et couvert.

Les automatisations existantes conservent leurs identifiants, leurs filtres et
leur comportement. L’APK Android 2.7.4 build 2, révision `43c042debda2`, reste
utilisable avec son association actuelle.

## Mettre à jour et vérifier

Sauvegardez Home Assistant. Dans **HACS → Horéveil → Retélécharger**, choisissez
**0.6.0-beta.2** dans les préversions et redémarrez en gardant l’entrée Horéveil.
Après mise à jour, sélectionnez **Quand un réveil commence à sonner** dans une
règle de test à décalage zéro. Vérifiez une exécution pour un réveil normal,
puis une pour un réveil progressif. Confirmez que votre ancienne règle
spécifique ne réagit qu’au type de sonnerie qu’elle cible. Essayez un filtre par
catégorie et vérifiez que le retrait d’un partage rend la référence indisponible.

Pour revenir en arrière, retéléchargez **0.6.0-beta.1**, puis redémarrez en
gardant l’entrée Horéveil.

[Guide des déclencheurs et conditions](DECLENCHEURS_AVANCES.md)
