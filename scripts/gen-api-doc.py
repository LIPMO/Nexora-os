#!/usr/bin/env python3
"""Generate docs/API.md from the FastAPI route sources (method, path, required permission)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROUTES = ROOT / "src/nexora/server/routes"
DECO = re.compile(r'@router\.(get|post|patch|delete|put)\("([^"]+)"')
PREFIX = re.compile(r'APIRouter\(prefix="([^"]*)"')

rows = []
for f in sorted(ROUTES.glob("*.py")):
    src = f.read_text()
    m = PREFIX.search(src)
    prefix = m.group(1) if m else ""
    lines = src.splitlines()
    for i, line in enumerate(lines):
        d = DECO.search(line)
        if not d:
            continue
        sig = ""
        for j in range(i + 1, min(i + 8, len(lines))):
            sig += lines[j]
            if lines[j].rstrip().endswith(":"):
                break
        perm = re.search(r'require\("([^"]+)"\)', sig)
        if perm:
            access = f"`{perm.group(1)}`"
        elif "Depends(principal)" in sig:
            access = "session (console locale ou connexion)"
        else:
            access = "public / contrôle dans la fonction"
        doc = ""
        for j in range(i + 1, min(i + 12, len(lines))):
            ds = re.search(r'"""(.+?)(?:"""|$)', lines[j])
            if ds:
                doc = ds.group(1).strip()
                break
            if lines[j].startswith("@router"):
                break
        rows.append((f.stem, d.group(1).upper(), prefix + d.group(2), access, doc))

out = ["# API NEXORA", "",
       "Généré par `scripts/gen-api-doc.py` à partir du code. Toutes les routes sont sous `/api`.", "",
       "## Authentification", "",
       "- **Console TV** (`127.0.0.1:8080`) : requêtes locales uniquement ; rôle `console`. "
       "L'administration exige un jeton obtenu par code PIN (`POST /api/auth/pin`, en-tête `X-Nexora-Token`, 10 min).",
       "- **Dashboard** (`https://<ip>:8443`) : réseau local uniquement ; `POST /api/auth/login` crée un cookie de session "
       "`HttpOnly; Secure; SameSite=Strict` (12 h, 30 min d'inactivité). Toute requête non-GET doit porter `X-Nexora-CSRF: 1`.",
       "- Verrouillage : 5 échecs en 15 min → attente progressive (60 s doublée, jusqu'à 1 h).",
       "- Opérations destructives : corps `{\"confirm\": true}` obligatoire (sinon HTTP 428).", "",
       "## Permissions", "",
       "| Rôle | Permissions |", "|---|---|",
       "| viewer (lecture seule) | read |",
       "| console | read, play, store.install, network.manage, power, settings.personal |",
       "| admin | tout : + admin, logs, backup, users, services |", ""]
section = None
for mod, method, path, access, doc in rows:
    if mod != section:
        section = mod
        out += ["", f"## {mod}", "", "| Méthode | Route | Accès | Description |", "|---|---|---|---|"]
    out.append(f"| {method} | `{path}` | {access} | {doc} |")
(ROOT / "docs/API.md").write_text("\n".join(out) + "\n")
print(f"{len(rows)} routes -> docs/API.md")
