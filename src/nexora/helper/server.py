"""Helper daemon: newline-delimited JSON over a Unix socket.

Request : {"action": "...", "params": {...}}
Replies : zero or more {"progress": pct, "message": "..."} then
          {"ok": true, "result": ...} or {"ok": false, "error": "..."}

Access control: socket mode 0660 group ``nexora`` + SO_PEERCRED check.
The socket is normally handed over by systemd (``nexora-helper.socket``).
"""
from __future__ import annotations

import grp
import json
import os
import pwd
import socket
import socketserver
import struct
import sys
import traceback

from .actions import HelperContext, dispatch, redact

ALLOWED_GROUP = "nexora"
MAX_REQUEST = 64 * 1024


def peer_uid(sock: socket.socket) -> int:
    creds = sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
    _pid, uid, _gid = struct.unpack("3i", creds)
    return uid


def uid_allowed(uid: int, group: str = ALLOWED_GROUP) -> bool:
    if uid == 0:
        return True
    try:
        user = pwd.getpwuid(uid)
        g = grp.getgrnam(group)
    except KeyError:
        return False
    return user.pw_gid == g.gr_gid or user.pw_name in g.gr_mem


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


class Handler(socketserver.StreamRequestHandler):
    ctx: HelperContext

    def send(self, obj: dict) -> None:
        try:
            self.wfile.write((json.dumps(obj, ensure_ascii=False, default=str) + "\n").encode())
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass

    def handle(self) -> None:
        uid = peer_uid(self.request)
        if not uid_allowed(uid):
            log(f"refus: uid {uid} non autorisé")
            self.send({"ok": False, "error": "accès refusé"})
            return
        line = self.rfile.readline(MAX_REQUEST + 1)
        if len(line) > MAX_REQUEST:
            self.send({"ok": False, "error": "requête trop volumineuse"})
            return
        try:
            req = json.loads(line)
            name, params = req["action"], req.get("params", {})
        except (ValueError, KeyError, TypeError):
            self.send({"ok": False, "error": "requête invalide"})
            return
        log(f"uid={uid} action={name} params={json.dumps(redact(params) if isinstance(params, dict) else '?')}")
        try:
            result = dispatch(self.ctx, name, params,
                              lambda pct, msg: self.send({"progress": int(pct), "message": str(msg)[:200]}))
            self.send({"ok": True, "result": result})
        except Exception as e:  # noqa: BLE001 - every failure is reported to the caller
            log(f"action={name} échec: {e}")
            if os.environ.get("NEXORA_DEBUG"):
                traceback.print_exc()
            self.send({"ok": False, "error": str(e) or e.__class__.__name__})


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True
    allow_reuse_address = True


def serve(ctx: HelperContext | None = None, socket_path: str | None = None) -> None:
    ctx = ctx or HelperContext()
    Handler.ctx = ctx
    listen_fds = int(os.environ.get("LISTEN_FDS", "0"))
    if listen_fds >= 1 and os.environ.get("LISTEN_PID") == str(os.getpid()):
        # systemd socket activation: fd 3
        srv = Server.__new__(Server)
        socketserver.BaseServer.__init__(srv, "", Handler)
        srv.socket = socket.socket(fileno=3)
        srv.server_address = srv.socket.getsockname()
    else:
        path = socket_path or str(ctx.paths.helper_socket)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if os.path.exists(path):
            os.unlink(path)
        srv = Server(path, Handler)
        try:
            os.chown(path, 0, grp.getgrnam(ALLOWED_GROUP).gr_gid)
        except (KeyError, PermissionError):
            pass
        os.chmod(path, 0o660)
    log("nexora-helper prêt")
    try:
        srv.serve_forever()
    finally:
        srv.server_close()
