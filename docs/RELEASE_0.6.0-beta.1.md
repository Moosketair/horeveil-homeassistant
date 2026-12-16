# Horéveil Home Assistant 0.6.0-beta.1

Préversion pour Home Assistant Core 2026.10.0 ou ultérieur.

- Les associations HTTPS signées, les webhooks historiques, le calendrier, le
  catalogue, les états, les prévisions et les automatismes restent utilisables.
  Les règles de partage et leurs retraits sont conservés.
- Les sondes expérimentales de pilotage via Companion introduites dans
  0.6.0-alpha.1 sont retirées. La clé YAML `horeveil.companion_probe` est
  ignorée et déclenche un avertissement au démarrage. Retirez cette clé de
  `configuration.yaml`, puis retirez le bloc `horeveil` s'il est vide. Mettez
  hors service les automatismes expérimentaux qui appellent
  `horeveil.companion_probe` ou `horeveil.companion_probe_result`.
- L'APK Android 2.7.4 build 2, révision `43c042debda2`, reste compatible avec
  les flux conservés. La mise à jour de l'intégration s'effectue sans
  migration Android ni nouvel appairage.

## Mettre à jour ou revenir en arrière

Faites une sauvegarde Home Assistant. Dans **HACS → Horéveil**, choisissez
**Retélécharger**, puis **Besoin d'une autre version ?** et sélectionnez
**0.6.0-beta.1** parmi les préversions. Redémarrez Home Assistant en conservant
l'entrée Horéveil et son association.

Pour revenir en arrière, utilisez le même menu pour retélécharger votre
version précédente (`0.5.4-beta.2` ou `0.6.0-alpha.1`), puis redémarrez.
Gardez la clé `companion_probe` retirée lors d'un retour vers l'alpha pour
laisser ses sondes désactivées. Le retour en place conserve la configuration
et l'association. Gardez la sauvegarde pour le cas où une restauration de
la configuration serait nécessaire.

## Vérification après mise à jour

Avec un réveil de test partagé, vérifiez la mise à jour du calendrier, des
états et des prévisions. Exercez un automatisme existant sur événement et un
déclenchement avancé, puis vérifiez leurs traces. Retirez le partage du
réveil, vérifiez le retrait des données sur Home Assistant, rétablissez le
partage et vérifiez le retour de la même cible. Si vous utilisez un webhook
historique, vérifiez aussi qu'une livraison déclenche toujours le flux
attendu.
