# Horéveil pour Home Assistant 0.5.1-beta.2

Cette préversion améliore les déclencheurs natifs sur **Home Assistant 2026.10.0** ou ultérieur. Elle reste compatible avec Horéveil Android **2.7.4 build 2**, révision **`d28519f3fb74`**. Depuis la bêta précédente, conservez votre entrée Horéveil et l’association existante lors de la mise à jour. [Guide d’installation et exemples](GUIDE_EVENEMENTS_TEMPS_REEL.md)

## Déclencheurs et libellés

- Les noms uniques, comme **Soir**, restent courts. Un nom de téléphone, une catégorie ou un identifiant est ajouté lorsque nécessaire pour distinguer les homonymes.
- Le nom personnalisé dans le registre des appareils Home Assistant est prioritaire. Lorsque le catalogue autorise le partage des noms, le libellé du panneau Horéveil sert de nom par défaut. Un alias stable prend le relais en l’absence de libellé ou lorsque le partage est désactivé.
- Choisissez directement l’appareil **Travail** ou **Personnel** pour limiter les menus Réveil et Mode à cette catégorie. La nouvelle aide des déclencheurs globaux indique ce parcours.
- Les identifiants des appareils, des entités et des sélections restent stables. Les automatisations existantes et leurs filtres sont conservés, y compris les références qui s’affichent comme **Indisponible** après un retrait.

## Limites de l’éditeur et du nom Android

Dans l’éditeur natif Home Assistant, la sélection d’une catégorie comme filtre du déclencheur global ne recharge pas les autres menus. Les listes restent indépendantes et les filtres se combinent par ET. Si un changement de catégorie rend une sélection incompatible, choisissez une valeur compatible ou remettez le filtre concerné sur **Tous**.

La synchronisation du nom personnalisé configuré dans Android sera étudiée en 0.5.2. Les autres limites de la bêta précédente restent applicables. [Limites de la bêta précédente](RELEASE_0.5.1-beta.1.md#limites-connues)
