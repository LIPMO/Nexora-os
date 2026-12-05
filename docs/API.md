# API NEXORA

Généré par `scripts/gen-api-doc.py` à partir du code. Toutes les routes sont sous `/api`.

## Authentification

- **Console TV** (`127.0.0.1:8080`) : requêtes locales uniquement ; rôle `console`. L'administration exige un jeton obtenu par code PIN (`POST /api/auth/pin`, en-tête `X-Nexora-Token`, 10 min).
- **Dashboard** (`https://<ip>:8443`) : réseau local uniquement ; `POST /api/auth/login` crée un cookie de session `HttpOnly; Secure; SameSite=Strict` (12 h, 30 min d'inactivité). Toute requête non-GET doit porter `X-Nexora-CSRF: 1`.
- Verrouillage : 5 échecs en 15 min → attente progressive (60 s doublée, jusqu'à 1 h).
- Opérations destructives : corps `{"confirm": true}` obligatoire (sinon HTTP 428).

## Permissions

| Rôle | Permissions |
|---|---|
| viewer (lecture seule) | read |
| console | read, play, store.install, network.manage, power, settings.personal |
| admin | tout : + admin, logs, backup, users, services |


## admin

| Méthode | Route | Accès | Description |
|---|---|---|---|
| GET | `/api/backups` | `read` |  |
| POST | `/api/backups` | `backup` |  |
| POST | `/api/backups/{bid}/verify` | `backup` |  |
| POST | `/api/backups/{bid}/restore` | `backup` |  |
| POST | `/api/backups/{bid}/delete` | `backup` |  |
| POST | `/api/backups/{bid}/export` | `backup` |  |
| GET | `/api/updates/preflight` | `admin` |  |
| POST | `/api/updates/check` | `admin` |  |
| POST | `/api/updates/run` | `admin` |  |
| GET | `/api/updates/nexora` | `read` | Is a newer NEXORA version published? (never fails: errors are returned as a message). |
| POST | `/api/updates/nexora` | `admin` |  |
| GET | `/api/remote/status` | `read` |  |
| POST | `/api/remote/ssh` | `admin` |  |
| POST | `/api/remote/vnc/start` | `admin` |  |
| POST | `/api/remote/vnc/stop` | session (console locale ou connexion) |  |
| POST | `/api/remote/vnc/request-control` | `admin` |  |
| POST | `/api/remote/vnc/requests/{rid}/answer` | session (console locale ou connexion) |  |
| GET | `/api/remote/vnc/requests/{rid}` | `admin` |  |

## auth

| Méthode | Route | Accès | Description |
|---|---|---|---|
| POST | `/api/auth/login` | public / contrôle dans la fonction |  |
| POST | `/api/auth/pin` | public / contrôle dans la fonction |  |
| POST | `/api/auth/logout` | session (console locale ou connexion) |  |
| GET | `/api/auth/me` | session (console locale ou connexion) |  |
| POST | `/api/auth/password` | `admin` |  |
| POST | `/api/auth/pin/set` | `admin` |  |
| GET | `/api/users` | `users` |  |
| POST | `/api/users` | `users` |  |
| DELETE | `/api/users/{username}` | `users` |  |
| GET | `/api/setup/status` | session (console locale ou connexion) |  |
| POST | `/api/setup/admin` | public / contrôle dans la fonction | Create the first administrator: console only, and only while none exists. |
| POST | `/api/setup/step/{step}` | session (console locale ou connexion) |  |
| POST | `/api/setup/complete` | session (console locale ou connexion) |  |

## games

| Méthode | Route | Accès | Description |
|---|---|---|---|
| GET | `/api/games/library` | `read` |  |
| GET | `/api/games/recent` | `read` |  |
| GET | `/api/games/stats` | `read` |  |
| POST | `/api/games/{gid}/launch` | `play` |  |
| POST | `/api/games/{gid}/favorite` | `play` |  |
| DELETE | `/api/games/{gid}` | `admin` |  |
| POST | `/api/games/import` | `admin` |  |
| GET | `/api/games/cover/{system}/media/{name}` | `read` |  |
| GET | `/api/session/status` | `read` |  |
| POST | `/api/session/stop` | `play` |  |
| POST | `/api/session/focus/{target}` | `play` |  |
| GET | `/api/session/display` | `read` |  |
| POST | `/api/session/display` | `settings.personal` |  |
| GET | `/api/session/audio` | `read` |  |
| POST | `/api/session/audio` | `settings.personal` |  |
| POST | `/api/apps/{app_id}/launch` | `play` |  |
| GET | `/api/cloud/services` | `read` |  |
| POST | `/api/cloud/{service_id}/launch` | `play` |  |
| GET | `/api/moonlight` | `read` |  |
| GET | `/api/moonlight/discover` | `read` |  |
| POST | `/api/moonlight/hosts` | `play` |  |
| DELETE | `/api/moonlight/hosts/{address}` | `play` |  |
| POST | `/api/moonlight/hosts/{address}/pair` | `play` |  |
| GET | `/api/moonlight/hosts/{address}/apps` | `read` |  |
| POST | `/api/moonlight/hosts/{address}/stream` | `play` |  |
| GET | `/api/moonlight/hosts/{address}/diagnose` | `read` |  |

## network

| Méthode | Route | Accès | Description |
|---|---|---|---|
| GET | `/api/network/bluetooth` | `read` |  |
| POST | `/api/network/bluetooth/power` | `network.manage` |  |
| POST | `/api/network/bluetooth/scan` | `network.manage` |  |
| POST | `/api/network/bluetooth/devices/{mac}/{op}` | `network.manage` |  |
| GET | `/api/network/status` | `read` |  |
| GET | `/api/network/wifi` | `read` |  |
| POST | `/api/network/wifi/connect` | `network.manage` |  |
| POST | `/api/network/wifi/radio` | `network.manage` |  |
| POST | `/api/network/disconnect` | `network.manage` |  |
| POST | `/api/network/reconnect` | `network.manage` |  |
| GET | `/api/network/profiles` | `read` |  |
| DELETE | `/api/network/profiles/{uuid}` | `network.manage` |  |
| POST | `/api/network/dns` | `admin` |  |
| GET | `/api/network/diagnose` | `read` |  |
| GET | `/api/network/ping` | `read` |  |

## store

| Méthode | Route | Accès | Description |
|---|---|---|---|
| GET | `/api/store/catalog` | `read` |  |
| GET | `/api/store/apps/{app_id}` | `read` |  |
| POST | `/api/store/apps/{app_id}/{action}` | `store.install` |  |
| GET | `/api/store/history` | `read` |  |
| GET | `/api/store/updates` | `read` |  |

## system

| Méthode | Route | Accès | Description |
|---|---|---|---|
| GET | `/api/health` | public / contrôle dans la fonction |  |
| GET | `/api/system/overview` | `read` |  |
| GET | `/api/system/hardware` | `read` |  |
| GET | `/api/system/disks` | `read` |  |
| POST | `/api/system/diskguard` | `admin` |  |
| POST | `/api/disks/mount` | `admin` |  |
| POST | `/api/disks/unmount` | `admin` |  |
| GET | `/api/system/persistence` | `read` |  |
| POST | `/api/system/persistence/setup` | session (console locale ou connexion) |  |
| GET | `/api/system/install` | `read` |  |
| POST | `/api/system/install` | session (console locale ou connexion) |  |
| GET | `/api/system/services` | `read` |  |
| POST | `/api/system/services/{unit}` | `services` |  |
| POST | `/api/system/services/{unit}/restart` | `services` |  |
| GET | `/api/system/logs` | `logs` |  |
| GET | `/api/system/events` | `read` |  |
| POST | `/api/system/power` | `power` |  |
| GET | `/api/settings` | `read` |  |
| PATCH | `/api/settings` | `read` |  |
| GET | `/api/notifications` | `read` |  |
| GET | `/api/notifications/stream` | `read` |  |
| GET | `/api/jobs` | `read` |  |
| GET | `/api/jobs/{job_id}` | `read` |  |
| GET | `/api/wallpapers` | `read` |  |
| GET | `/api/wallpapers/{name}` | `read` |  |
| POST | `/api/wallpapers` | `settings.personal` |  |
