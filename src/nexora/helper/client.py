"""Clients for the privileged helper."""
from __future__ import annotations

import json
import socket
from typing import Any
from collections.abc import Callable

Progress = Callable[[int, str], None]


class HelperError(RuntimeError):
    pass


class HelperClient:
    def call(self, action: str, params: dict | None = None, progress: Progress | None = None,
             timeout: float = 7200) -> Any:
        raise NotImplementedError


class SocketHelperClient(HelperClient):
    def __init__(self, path: str):
        self.path = path

    def call(self, action, params=None, progress=None, timeout=7200):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(timeout)
        try:
            s.connect(self.path)
        except OSError as e:
            s.close()
            raise HelperError("assistant système indisponible") from e
        with s, s.makefile("rwb") as f:
            f.write((json.dumps({"action": action, "params": params or {}}) + "\n").encode())
            f.flush()
            for line in f:
                msg = json.loads(line)
                if "progress" in msg:
                    if progress:
                        progress(msg["progress"], msg.get("message", ""))
                    continue
                if msg.get("ok"):
                    return msg.get("result")
                raise HelperError(msg.get("error", "erreur inconnue"))
        raise HelperError("réponse incomplète de l'assistant système")


class InProcessHelper(HelperClient):
    """Runs actions in-process. Used by tests and the development server
    (with a sandboxed NEXORA_ROOT and, in tests, a FakeRunner)."""

    def __init__(self, ctx):
        from .actions import HelperContext
        if not isinstance(ctx, HelperContext):
            ctx = HelperContext(paths=ctx.paths, runner=ctx.runner)
        self.ctx = ctx
        self.calls: list[tuple[str, dict]] = []

    def call(self, action, params=None, progress=None, timeout=7200):
        from .actions import dispatch
        params = params or {}
        self.calls.append((action, params))
        try:
            return dispatch(self.ctx, action, params, progress or (lambda p, m: None))
        except Exception as e:  # noqa: BLE001
            raise HelperError(str(e)) from e
