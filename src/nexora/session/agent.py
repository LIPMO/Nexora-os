"""Session agent: launches games/apps in the X session and watches the Guide button.

Runs as the unprivileged ``player`` user. Listens on
``/run/nexora-session/session.sock`` (group ``nexora-session``, which only the
API service account belongs to). Every launch spec is re-validated with
:func:`nexora.gaming.launch.validate_spec`.
"""
from __future__ import annotations

import json
from collections import deque
import os
import signal
import socket
import socketserver
import subprocess
import sys
import threading
import time
from pathlib import Path

from ..gaming import launch, moonlight
from . import media
from ..paths import Paths, get_paths
from ..store.catalog import Catalog

UI_CLASS = "nexora-ui"


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


class Agent:
    def __init__(self, paths: Paths | None = None):
        self.paths = paths or get_paths()
        self.catalog = Catalog(self.paths.catalog_dir)
        self.proc: subprocess.Popen | None = None
        self.current: dict | None = None
        self.last_exit: dict | None = None
        self.finished: deque[dict] = deque(maxlen=50)   # pulled by the API for play time
        self.guide_events = 0
        self.lock = threading.RLock()

    # --- window helpers -----------------------------------------------------
    def _xdotool(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["xdotool", *args], capture_output=True, text=True, timeout=5)

    def focus_ui(self) -> None:
        try:
            r = self._xdotool("search", "--classname", UI_CLASS)
            wins = r.stdout.split()
            if wins:
                self._xdotool("windowactivate", "--sync", wins[-1])
        except (OSError, subprocess.SubprocessError):
            pass

    def focus_app(self) -> bool:
        with self.lock:
            if not self.proc or self.proc.poll() is not None:
                return False
            try:
                r = self._xdotool("search", "--pid", str(self.proc.pid))
                wins = r.stdout.split()
                if wins:
                    self._xdotool("windowactivate", wins[-1])
                    return True
            except (OSError, subprocess.SubprocessError):
                pass
        return False

    # --- process management -------------------------------------------------
    def launch(self, spec: dict) -> dict:
        argv = launch.validate_spec(spec, self.paths, self.catalog)
        with self.lock:
            self.stop()
            env = dict(os.environ)
            env.setdefault("DISPLAY", ":0")
            if argv and argv[0] == "retroarch":
                from ..gaming import library
                launch.write_retroarch_config(self.paths, library.load_systems(self.paths))
            if spec.get("kind") == "game" and any(Path(p).exists() for p in ("/usr/games/gamemoderun", "/usr/bin/gamemoderun")):
                argv = ["gamemoderun", *argv]
            log(f"lancement: {spec.get('title')} -> {argv[0]}")
            self.proc = subprocess.Popen(argv, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                         stderr=subprocess.PIPE, start_new_session=True)
            self.current = {"title": spec.get("title"), "kind": spec.get("kind"), "item_id": spec.get("item_id"),
                            "pid": self.proc.pid, "started": time.time()}
            threading.Thread(target=self._watch, args=(self.proc, dict(self.current)), daemon=True).start()
            return dict(self.current)

    def _watch(self, proc: subprocess.Popen, info: dict) -> None:
        _, err = proc.communicate()
        ended = time.time()
        os.sync()   # the game just wrote its saves: push them to the USB key / disk right now
        with self.lock:
            # Counted even when the game was replaced by another launch (self.proc already moved on).
            if info.get("item_id") and info.get("started"):
                self.finished.append({**{k: info.get(k) for k in ("item_id", "kind", "title", "started")}, "ended": ended})
            if self.proc is proc:
                tail = (err or b"").decode("utf-8", "replace").strip().splitlines()[-5:]
                self.last_exit = {**info, "returncode": proc.returncode, "ended": ended, "stderr": tail}
                self.proc, self.current = None, None
        self.focus_ui()

    def stop(self) -> bool:
        with self.lock:
            proc = self.proc
            if not proc or proc.poll() is not None:
                return False
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                return False
        for _ in range(50):
            if proc.poll() is not None:
                break
            time.sleep(0.1)
        if proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        return True

    def status(self) -> dict:
        with self.lock:
            running = self.current if self.proc and self.proc.poll() is None else None
            return {"running": running, "last_exit": self.last_exit, "guide_events": self.guide_events,
                    "finished": list(self.finished)}

    def capture(self, spec: dict, timeout: float = 150) -> dict:
        """Run a short Moonlight CLI command (list/pair) and capture its output."""
        argv = spec.get("argv") or []
        base = moonlight.base_cmd()
        if argv[:3] != base or len(argv) < 5 or argv[3] not in ("list", "pair"):
            raise ValueError("commande non autorisée")
        moonlight.check_address(argv[4])
        env = dict(os.environ)
        env.setdefault("DISPLAY", ":0")
        try:
            r = subprocess.run(argv, capture_output=True, text=True, timeout=min(timeout, 90), env=env)
            return {"returncode": r.returncode, "stdout": r.stdout[-8000:], "stderr": r.stderr[-4000:]}
        except subprocess.TimeoutExpired:
            return {"returncode": 124, "stdout": "", "stderr": "délai dépassé"}

    # --- Guide button ----------------------------------------------------------
    def watch_guide_button(self) -> None:
        try:
            import evdev
        except ImportError:
            log("python3-evdev absent : bouton Guide non surveillé")
            return
        watched: dict[str, threading.Thread] = {}

        def reader(path: str) -> None:
            try:
                dev = evdev.InputDevice(path)
                pressed_at = 0.0
                for ev in dev.read_loop():
                    if ev.type == evdev.ecodes.EV_KEY and ev.code == evdev.ecodes.BTN_MODE:
                        if ev.value == 1:
                            pressed_at = time.monotonic()
                        elif ev.value == 0:
                            held = time.monotonic() - pressed_at
                            self.guide_events += 1
                            if held > 1.2 and self.current:
                                log("Guide maintenu : fermeture de l'application")
                                self.stop()
                            self.focus_ui()
            except OSError:
                pass
            finally:
                watched.pop(path, None)

        while True:
            for path in evdev.list_devices():
                if path in watched:
                    continue
                try:
                    caps = evdev.InputDevice(path).capabilities().get(evdev.ecodes.EV_KEY, [])
                except OSError:
                    continue
                if evdev.ecodes.BTN_MODE in caps:
                    t = threading.Thread(target=reader, args=(path,), daemon=True)
                    watched[path] = t
                    t.start()
            time.sleep(3)


class Handler(socketserver.StreamRequestHandler):
    agent: Agent

    def handle(self) -> None:
        try:
            req = json.loads(self.rfile.readline(256 * 1024))
            op = req.get("op")
            if op == "launch":
                res = self.agent.launch(req["spec"])
            elif op == "stop":
                res = {"stopped": self.agent.stop()}
            elif op == "status":
                res = self.agent.status()
            elif op == "focus_ui":
                self.agent.focus_ui()
                res = {"ok": True}
            elif op == "focus_app":
                res = {"ok": self.agent.focus_app()}
            elif op == "capture":
                res = self.agent.capture(req["spec"])
            elif op == "display":
                res = media.display_status()
            elif op == "set_display":
                res = media.set_display(str(req.get("output", "")), str(req.get("mode", "")))
            elif op == "audio":
                res = media.audio_status()
            elif op == "set_audio":
                res = media.set_audio(req.get("volume"), req.get("muted"))
            else:
                raise ValueError("opération inconnue")
            out = {"ok": True, "result": res}
        except Exception as e:  # noqa: BLE001
            out = {"ok": False, "error": str(e)}
        self.wfile.write((json.dumps(out, default=str) + "\n").encode())


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


def serve(paths: Paths | None = None) -> None:
    agent = Agent(paths)
    Handler.agent = agent
    sock = agent.paths.session_socket
    sock.parent.mkdir(parents=True, exist_ok=True)
    if sock.exists():
        sock.unlink()
    srv = Server(str(sock), Handler)
    os.chmod(sock, 0o660)
    threading.Thread(target=agent.watch_guide_button, daemon=True).start()
    log(f"agent de session prêt sur {sock}")
    srv.serve_forever()


class SessionClient:
    def __init__(self, path: str):
        self.path = path

    def call(self, op: str, timeout: float = 30, **kw):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(timeout)
        try:
            s.connect(self.path)
            s.sendall((json.dumps({"op": op, **kw}) + "\n").encode())
            data = b""
            while not data.endswith(b"\n"):
                chunk = s.recv(65536)
                if not chunk:
                    break
                data += chunk
        except OSError as e:
            raise RuntimeError("session graphique indisponible") from e
        finally:
            s.close()
        msg = json.loads(data) if data else {"ok": False, "error": "réponse vide"}
        if not msg.get("ok"):
            raise RuntimeError(msg.get("error"))
        return msg["result"]
