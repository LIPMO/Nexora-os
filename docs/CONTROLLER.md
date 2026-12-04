# Manettes

## Correspondance des boutons dans l'interface NEXORA

| Bouton Xbox | Action | Clavier (secours) |
|---|---|---|
| **A** | Valider | Entrée / Espace |
| **B** | Retour | Échap / Retour arrière |
| **X** | Options de l'écran (recherche, filtres…) | X |
| **Y** | Administration (code PIN) | Y |
| **LB / RB** | Onglet précédent / suivant | Q / E |
| **Menu** (☰) | Menu rapide (reprendre/quitter le jeu, volume, accueil, verrouillage, alimentation) | M |
| **View** (⧉) | Tableau de bord (CPU, RAM, réseau, température) | V |
| **Xbox** (appui court) | Retour à l'accueil | Origine |
| **Xbox** (appui long > 1,2 s) | Quitter le jeu ou l'application en cours | — |
| Croix / joystick gauche | Déplacement du focus | Flèches |

La zone morte du joystick se règle dans *Paramètres → Manettes* (0,35 par défaut). L'inversion A/B (habitude Nintendo) est disponible au même endroit.

## Dans les jeux

- **RetroArch** : profils automatiques fournis pour les manettes Xbox 360, One et Series (pilote `xpad`). Raccourcis : **View + Menu** quitte le jeu (en plus du bouton Xbox maintenu) ; **View + RB / LB** sauvegarde / charge l'état ; **View + Y** ouvre le menu RetroArch.
- **Moonlight, Steam, cloud** : la manette est transmise telle quelle à l'application.

## Plusieurs manettes

Toutes les manettes connectées sont lues par l'interface. Chaque manette pilote le focus, et la barre d'état indique leur nombre. Dans RetroArch, les joueurs sont attribués dans l'ordre de connexion.

## Clavier virtuel

Les champs texte (recherche, mots de passe Wi-Fi, nom d'hôte Moonlight) ouvrent un clavier AZERTY à l'écran : **A** saisit la touche, **B** annule, **X** efface, **Menu** valide. Les mots de passe sont masqués, et ne sont jamais journalisés ni affichés.

## Connexions

| Type | Prise en charge | Statut |
|---|---|---|
| Xbox 360 / One / Series en USB | Pilote noyau `xpad` | Implémentée — En attente de test physique |
| Xbox One S / Series en Bluetooth | BlueZ. Appairage via `bluetoothctl` (SSH) pour l'instant. Une mise à jour du firmware de la manette peut être nécessaire (Series : Bluetooth LE) | Limitée — En attente de test physique |
| Adaptateur sans fil Xbox (dongle) | Nécessite le pilote externe `xone`, non inclus (hors dépôts Debian) | Incompatible pour l'instant |
| Autres manettes (8BitDo, DualShock, génériques) | Gamepad API au mapping standard quand le navigateur le reconnaît ; profils RetroArch automatiques fournis par Debian | En attente de test physique |
