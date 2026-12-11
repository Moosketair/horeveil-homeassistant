# Horéveil Home Assistant 0.6.0-alpha.1

Préversion expérimentale du lot 04.1, destinée uniquement à qualifier le transport Companion. Home Assistant Core 2026.10.0 minimum.

## Activer le test

Dans HACS, ouvrir Horéveil, choisir **Retélécharger**, puis sélectionner **0.6.0-alpha.1**. Le test est désactivé par défaut. Ajouter la clé au bloc existant dans `configuration.yaml`, puis redémarrer Home Assistant.

```yaml
horeveil:
  companion_probe: true
```

Conserver l’association HTTPS signée et les partages existants. L’APK quotidien Horéveil 2.7.4 build 2 doit continuer à fonctionner avec cette intégration. Pour recevoir le ping de test, utiliser le candidat Horéveil 2.7.4 build 2 `companionDebug` (révision `e416513281b2`) et l’application officielle Home Assistant Companion sur le même téléphone.

Dans **Outils de développement → Actions**, choisir **Tester le transport Companion** (`horeveil.companion_probe`). Renseigner `pairing_id` avec l’identifiant affiché dans le panneau Horéveil et `notify_service` avec l’action `notify.mobile_app_…` de ce téléphone.

Le ping ne pilote aucun réveil et ne modifie ni les réveils, ni les catégories, ni les modes. La remise à Companion, la récupération HTTPS et la confirmation signée sont des étapes distinctes. Seule la confirmation signée atteste le parcours complet.

## Limites de la qualification

En Doze profond vérifié sur l’émulateur API 37, le push local Companion a remis les trois signaux dans chaque condition. Le parcours HTTPS signé a abouti dans 0 essai sur 3 sans exemption de batterie et dans 1 essai sur 3 avec exemption. Ces résultats sont insuffisants pour garantir une remise fiable, même avec la batterie réglée sur **Non restreinte**. La recette physique sur Galaxy S25+ et la qualification du push distant restent à réaliser.

## Retour à 0.5.4-beta.2

Retirer `companion_probe: true` de `configuration.yaml` et conserver les autres réglages. Dans HACS, choisir **Retélécharger**, sélectionner **0.5.4-beta.2**, puis redémarrer Home Assistant. Conserver l’association, les partages et les données persistantes. Vérifier un échange signé habituel et la programmation du prochain réveil.
