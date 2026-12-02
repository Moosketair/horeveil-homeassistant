# Horéveil Home Assistant 0.5.2-beta.1

[English](RELEASE_0.5.2-beta.1.en.md)

Cette préversion requiert **Home Assistant 2026.10.0 ou ultérieur**. Les nouveaux états sont disponibles avec Horéveil Android **2.7.4 build 2**, révision embarquée `2412162f3346`, ou une version qui prend en charge `horeveil_state` v1. Le numéro de version Android seul ne suffit pas à identifier un APK compatible. Les anciennes versions Android conservent leurs fonctions de calendrier, d’événements et de catalogue selon les capacités qu’elles prennent en charge.

## Nouveautés

- **Par catégorie** · activation, filtrage et mode sélectionné manuellement, prochain réveil prévu avec heure cible et heure du premier son, sonnerie confirmée, reports et échéances.
- **Par téléphone** · prochain réveil prévu, sieste et sa phase, absences prévues en cours et à venir, dernière synchronisation et nom personnalisé. Un nom saisi dans le registre Home Assistant reste prioritaire.
- **Calendriers de catégorie** · prévisions en lecture seule sur 60 jours civils pour les catégories partagées. Chaque occurrence est placée à l’heure du premier son, qui peut précéder l’heure cible lors d’un crescendo. Le calendrier global garde sa destination propre.

## Activation

1. Utilisez une [association directe HTTPS signée](../README.md#synchronisation-directe). Dans le panneau **Horéveil** de Home Assistant, choisissez l’entrée de destination des événements et des états pour le téléphone.
2. Sur Android, ouvrez **Réglages → Automatisations → Home Assistant**, puis **États et calendriers par catégorie**. Activez les partages souhaités et sélectionnez les catégories. Les nouveaux réglages, dont le partage des noms et du nom du téléphone, sont désactivés par défaut, y compris après mise à niveau.
3. Consultez les appareils Horéveil et le calendrier natif de Home Assistant. Conservez votre entrée et votre association existantes lors d’une mise à jour.

La nouvelle projection passe par la liaison directe signée. Les webhooks historiques restent disponibles pour les usages déjà pris en charge.

## Fraîcheur et reprise

Les sonneries, reports et siestes deviennent indisponibles au plus tard cinq minutes après la production des états, ou plus tôt lorsque leur échéance le permet. Les prévisions et les absences ont leur propre date d’expiration. La configuration conserve la dernière valeur reçue et sa date de production.

Après épuisement des tentatives Android, le redémarrage de Home Assistant seul ne garantit pas une reprise immédiate. Le retour du réseau sur le téléphone peut relancer automatiquement la synchronisation. Touchez **Actualiser la disponibilité** dans la carte Android pour la relancer manuellement. La recette sur appareil physique et les mesures de consommation Android restent ouvertes.

[Installer la préversion](GUIDE_EVENEMENTS_TEMPS_REEL.md#installer-la-préversion) · [Contrat de projection](ETATS_HOME_ASSISTANT_V1.md)
