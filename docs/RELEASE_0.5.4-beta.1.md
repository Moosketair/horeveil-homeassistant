# Horéveil Home Assistant 0.5.4-beta.1

Horéveil ajoute un journal technique local et des capteurs de diagnostic pour la validité des prévisions et les déclenchements avancés. Les administrateurs peuvent télécharger le rapport de leur entrée depuis le menu standard Home Assistant et effacer le journal depuis **Outils de développement → Actions**.

Le rapport distingue les observations réelles du récepteur, les projections confirmées et les déclenchements remis à Home Assistant. Le journal se limite à sept jours glissants et à 5 Mo. Les associations existantes, le calendrier, le webhook, les événements et les automatisations gardent leurs identifiants et leurs contrats. Core **2026.10.0** reste la version minimale.

Les nouveaux capteurs de diagnostic sont `calendar_forecast_until`, `advanced_pending`, `state_forecast_validity` et `state_forecast_until`. Les capteurs existants `calendar_received_at`, `calendar_freshness` et `state_received_at` rejoignent la catégorie Diagnostic. Le journal local expurgé permet de suivre réceptions, refus, acquittements, publications d’événements et décisions du planificateur. La remise d’un déclenchement indique que Home Assistant a reçu le déclencheur. La trace de l’automatisation indique le résultat de ses actions.

L’APK Android qualifié, 2.7.4 build 2, révision `1abdf301500e`, reprend automatiquement après les erreurs transitoires. Six refus HTTP 403 du statut signé suspendent les requêtes automatiques de statut en conservant l’association et le retrait en attente. Après rétablissement du chemin HTTP, utilisez **Tester la connexion** ou **Relancer la synchronisation**. Un statut actif valide réarme les travaux nécessaires.

Les clients historiques conservent leurs contrats, dont la projection v1. Le calendrier signé a été confirmé avec l’APK de référence du lot 02. La recette de son catalogue et de ses événements est restée partielle en raison d’une incompatibilité du banc d’instrumentation. La suspension après six refus requiert l’APK Android corrigé.

La recette Android Galaxy S25+ et l’observation de batterie de plus de 48 heures sont favorables. La consommation réelle dépend des conditions d’usage. La recette physique avec cette préversion Home Assistant reste à effectuer.

[Guide des diagnostics et de la confidentialité](GUIDE_DIAGNOSTICS.md) · [English release notes](RELEASE_0.5.4-beta.1.en.md)
