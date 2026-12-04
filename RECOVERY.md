# Récupération et dépannage

## La clé ne démarre plus normalement après une coupure de courant

1. Au menu de démarrage, choisissez **« réparer la persistance »**. live-boot lance alors `fsck` sur la partition `nexora-data`, puis démarre normalement.
2. Si le problème persiste, choisissez **« session temporaire »** : le système démarre sans la partition de données, qui reste intacte. Depuis le dashboard web ou en SSH, exportez vos sauvegardes (*Sauvegardes → Exporter sur USB*).
3. Depuis un autre PC Linux, la partition `nexora-data` peut être vérifiée avec `sudo e2fsck -f /dev/sdX3` (adapter le nom).

## Restaurer une sauvegarde

- **Dashboard → Sauvegardes**, ou **Administration → Sauvegardes** sur la TV.
- Chaque restauration vérifie d'abord l'empreinte SHA-256 de l'archive, puis crée une **sauvegarde de sécurité** de l'état actuel.
- Les fichiers sont contrôlés avant extraction : pas de chemin hors des dossiers prévus, pas de liens ni de périphériques.
- La dernière sauvegarde valide n'est jamais supprimée, ni manuellement ni par la rotation automatique.

## Écran noir / pas d'image

- Choisissez **« graphismes sans échec »** au démarrage. C'est le cas fréquent avec la GT 710, qui fonctionne sous nouveau.
- Essayez une autre sortie (HDMI plutôt que VGA), ou un autre câble ou port de la TV.
- L'interface TV reste joignable via le dashboard : `https://nexora.local:8443` depuis un téléphone sur le même réseau.

## L'interface TV ne répond plus

- Maintenez le **bouton Xbox** plus d'une seconde : le jeu ou l'application en cours se ferme et l'interface revient.
- L'interface Chromium est relancée automatiquement si elle se ferme.
- Depuis le dashboard : *Services → Serveur NEXORA → Redémarrer*.

## Code PIN ou mot de passe administrateur oublié

Pour des raisons de sécurité, il n'y a pas de réinitialisation à distance. Deux options :
1. **Restaurer une sauvegarde** antérieure, si vous vous souvenez de l'ancien mot de passe.
2. **Réinitialiser les comptes** depuis un autre PC Linux : montez la partition `nexora-data` de la clé, puis supprimez `rw/var/lib/nexora/nexora.db` (ou renommez-le). Vous perdez les comptes, l'historique et les sessions ; les jeux et les réglages sont conservés. Au démarrage suivant, l'assistant propose de recréer l'administrateur.

## Wi-Fi : « mot de passe incorrect »

NEXORA supprime le profil après un échec : rien n'est conservé. Ressaisissez le mot de passe, en vérifiant les majuscules sur le clavier virtuel (touche Maj). Le **Diagnostic réseau** (*Paramètres → Réseau*) indique l'étape qui échoue (interface, IP, passerelle, DNS, Internet) et donne un conseil.

## Mise à jour interrompue

Relancez *Administration → Mises à jour → Installer*. La procédure exécute d'abord `dpkg --configure -a` et `apt-get -f install`, puis vérifie avec `dpkg --audit`. Une sauvegarde `pre-update` a été faite avant la première tentative.

## NEXORA installé sur disque ne démarre plus

1. Redémarrez et choisissez l'entrée **« NEXORA OS (graphismes sans échec) »** du menu GRUB (maintenez Maj ou Échap au démarrage pour l'afficher).
2. Sinon, démarrez sur la **clé NEXORA** : vos données sur le disque restent intactes. Depuis la clé, le disque installé est en lecture seule : *Administration → Disques* permet de le monter pour récupérer des fichiers.
3. En dernier recours, réinstallez depuis la clé (*Installer NEXORA OS sur un disque dur*). Le disque est alors effacé : faites d'abord une sauvegarde et exportez-la sur un autre support USB.

## Repartir de zéro

Réécrivez la clé avec `scripts/make-usb.sh` ou Etcher. **Exportez d'abord vos sauvegardes** sur un autre support USB.
