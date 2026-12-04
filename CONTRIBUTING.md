# Contribuer à NEXORA OS

## Environnement de développement

```sh
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q                 # tests unitaires et API
.venv/bin/ruff check .              # lint Python
shellcheck scripts/*.sh system/deb/usr/lib/nexora/*
scripts/test-ui.sh                  # tests Playwright de l'interface TV et du dashboard
```

**Serveurs de développement** (dossier racine jetable, commandes système en lecture seule) :
```sh
export NEXORA_ROOT=$(mktemp -d)
.venv/bin/nexora serve --mode console --dev                       # http://127.0.0.1:8080
.venv/bin/nexora serve --mode admin --dev --host 127.0.0.1        # http://localhost:8443
```
En mode `--dev`, le helper tourne dans le même processus avec un `DevRunner` qui **refuse toute commande modifiante** (systemctl, sfdisk, mkfs, nmcli, apt…). Il est impossible de modifier sa propre machine par accident.

**Image complète** :
```sh
scripts/build-iso.sh && scripts/test-vm.sh out/nexora-os-*-amd64.iso all
```

## Règles

- **Sécurité d'abord** : aucune commande construite par concaténation de chaînes ni avec `shell=True`. Les secrets ne vont jamais sur une ligne de commande ni dans un journal. Toute action privilégiée passe par une action du helper avec des paramètres validés, et chaque nouvelle action a ses tests.
- **Disques internes** : aucune fonctionnalité ne doit pouvoir écrire sur un disque interne.
- **Honnêteté** : une fonctionnalité non testée sur matériel réel est marquée « En attente de test physique » dans `PROJECT_STATUS.md`. Aucune performance n'est annoncée sans mesure.
- **Contenu** : aucun jeu, BIOS ou fichier propriétaire dans le dépôt. Les applications du Store proviennent de sources vérifiées : dépôts Debian ou Flathub.
- Les textes de l'interface sont en français.
- Chaque PR doit passer `ruff`, `shellcheck`, `pytest` et le test UI. Mettez à jour `CHANGELOG.md` et `PROJECT_STATUS.md`.

## Ajouter une application au Store

Ajoutez une entrée dans `store/catalog/<catégorie>.json` :
- `id` en minuscules ;
- `source` : `{"type": "apt", "packages": [...]}` ou `{"type": "flatpak", "remote": "flathub", "ref": "org.exemple.App"}` ;
- `compat` (RAM minimale, GPU, notes honnêtes) ;
- `launch` si l'application se lance depuis l'interface.

Le catalogue est validé au chargement et par les tests.

## Ajouter un système émulé

Ajoutez une entrée dans `gaming/systems.json` avec :
- les extensions acceptées ;
- les émulateurs (cœur libretro, paquet et identifiant Store, ou commande autonome avec `{rom}`, `{bios}`, `{romdir}`) ;
- les BIOS éventuels avec leur MD5 (jamais le fichier lui-même).
