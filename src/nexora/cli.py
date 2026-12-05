"""``nexora`` command-line entry point."""
from __future__ import annotations

import argparse
import getpass
import json
import os
import sys

from . import SLOGAN, __version__


def _serve(args) -> None:
    import uvicorn

    from .server.app import create_app
    from .server.state import AppState

    helper = None
    if args.dev:
        # Development: run privileged actions in-process inside a sandbox root.
        from .context import Context
        from .helper.client import InProcessHelper
        from .runner import DevRunner
        ctx = Context(runner=DevRunner())
        if str(ctx.paths.root) == "/":
            sys.exit("--dev exige NEXORA_ROOT vers un dossier de test (jamais / )")
        helper = InProcessHelper(ctx)
        st = AppState.create(args.mode, ctx, helper=helper)
    else:
        st = AppState.create(args.mode)
    app = create_app(st)
    if args.mode == "console":
        from .gaming.playtime import Syncer
        Syncer(st.db, st.session).start()   # play time is counted even if nobody opens the UI
    kw = {}
    if args.mode == "admin":
        tls = st.ctx.paths.tls_dir
        if (tls / "cert.pem").exists() and not args.dev:
            kw = {"ssl_certfile": str(tls / "cert.pem"), "ssl_keyfile": str(tls / "key.pem")}
    host = args.host or ("127.0.0.1" if args.mode == "console" else "0.0.0.0")  # noqa: S104 - LAN-only via nftables + app check
    port = args.port or (8080 if args.mode == "console" else st.settings.section("server")["admin_port"])
    uvicorn.run(app, host=host, port=port, log_level="warning", proxy_headers=False, server_header=False, **kw)


def _update(args) -> None:
    from .helper.client import SocketHelperClient
    from .paths import get_paths
    client = SocketHelperClient(str(get_paths().helper_socket))
    if args.target == "self":
        res = client.call("update.self_apply", {"auto": args.auto},
                          lambda p, m: print(f"[{p:3d}%] {m}", flush=True), timeout=2400)
    else:
        res = client.call("update.self_check", {}, timeout=60)
    print(json.dumps(res, ensure_ascii=False, indent=1))


def _helper(args) -> None:
    from .helper.server import serve
    serve(socket_path=args.socket)


def _session(args) -> None:
    from .session.agent import serve
    serve()


def _backup(args) -> None:
    from .helper.client import SocketHelperClient
    from .paths import get_paths
    client = SocketHelperClient(str(get_paths().helper_socket))
    if args.action == "create":
        from .config import Settings
        st = Settings(get_paths().settings_file)
        if args.auto and not st.section("backup")["auto"]:
            print("sauvegarde automatique désactivée")
            return
        res = client.call("backup.create", {"kind": "auto" if args.auto else "manual"},
                          lambda p, m: print(f"[{p:3d}%] {m}", flush=True))
    elif args.action == "list":
        res = client.call("backup.list")
    else:
        res = client.call("backup.verify", {"id": args.id})
    print(json.dumps(res, indent=1, ensure_ascii=False, default=str))


def _diskguard(args) -> None:
    from .context import Context
    from .system import disks
    report = disks.guard(Context()) if args.apply else {"disks": disks.classify(Context())}
    print(json.dumps(report, indent=1, ensure_ascii=False))


def _user(args) -> None:
    from .db import Database
    from .paths import get_paths
    from .security.auth import AuthError, AuthService
    auth = AuthService(Database(get_paths().db_file))
    if args.action == "list":
        for u in auth.list_users():
            print(f"{u['username']:20} {u['role']:7} {'(désactivé)' if u['disabled'] else ''}")
        return
    pw = os.environ.get("NEXORA_PASSWORD") or getpass.getpass("Mot de passe : ")
    try:
        auth.create_user(args.username, pw, args.role, os.environ.get("NEXORA_PIN") or None)
    except AuthError as e:
        sys.exit(str(e))
    print("compte créé")


def _status(args) -> None:
    from .context import Context
    from .system import metrics
    o = metrics.overview(Context())
    print(f"NEXORA OS {__version__} — {SLOGAN}")
    print(f"Hôte : {o['hostname']}  IP : {o['ip'] or 'hors ligne'}  Noyau : {o['kernel']}")
    print(f"CPU : {o['cpu'].get('percent')} %  RAM : {o['memory'].get('percent')} %")
    for s in o["storage"]:
        print(f"{s['label']:20} {s['used'] / 1024**3:6.1f} / {s['total'] / 1024**3:6.1f} Go")
    if o["ip"]:
        print(f"Dashboard : https://{o['ip']}:8443  (ou https://{o['hostname']}.local:8443)")


def _selftest(args) -> None:
    from .selftest import main
    sys.exit(main())


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="nexora", description=f"NEXORA OS — {SLOGAN}")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("serve", help="lancer l'API (console ou administration)")
    s.add_argument("--mode", choices=["console", "admin"], default="console")
    s.add_argument("--host")
    s.add_argument("--port", type=int)
    s.add_argument("--dev", action="store_true", help="développement : actions privilégiées en processus, NEXORA_ROOT requis")
    s.set_defaults(fn=_serve)

    h = sub.add_parser("helper", help="démon privilégié (root)")
    h.add_argument("--socket")
    h.set_defaults(fn=_helper)

    sub.add_parser("session", help="agent de session graphique").set_defaults(fn=_session)

    b = sub.add_parser("backup", help="sauvegardes")
    b.add_argument("action", choices=["create", "list", "verify"])
    b.add_argument("--auto", action="store_true")
    b.add_argument("--id")
    b.set_defaults(fn=_backup)

    up = sub.add_parser("update", help="mises à jour de NEXORA (check : vérifier, self : installer)")
    up.add_argument("target", choices=["check", "self"])
    up.add_argument("--auto", action="store_true", help="tâche planifiée : respecte le réglage et les parties en cours")
    up.set_defaults(fn=_update)

    d = sub.add_parser("diskguard", help="protection des disques internes")
    d.add_argument("--apply", action="store_true")
    d.set_defaults(fn=_diskguard)

    u = sub.add_parser("user", help="comptes")
    u.add_argument("action", choices=["add", "list"])
    u.add_argument("username", nargs="?")
    u.add_argument("--role", default="admin", choices=["admin", "viewer"])
    u.set_defaults(fn=_user)

    sub.add_parser("status", help="état du système").set_defaults(fn=_status)
    sub.add_parser("selftest", help="auto-test du système Live").set_defaults(fn=_selftest)

    args = p.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
