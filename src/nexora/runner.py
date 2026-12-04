"""Command execution abstraction.

All external commands go through a :class:`Runner`. Commands are always passed
as argument lists (never through a shell). Tests substitute
:class:`FakeRunner`, which records calls and returns scripted results.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass, field
from collections.abc import Callable, Sequence


@dataclass
class Result:
    returncode: int
    stdout: str = ""
    stderr: str = ""

    @property
    def ok(self) -> bool:
        return self.returncode == 0


class CommandError(RuntimeError):
    def __init__(self, argv: Sequence[str], result: Result):
        self.argv = list(argv)
        self.result = result
        msg = (result.stderr or result.stdout or "").strip().splitlines()
        super().__init__(f"{argv[0]} a échoué (code {result.returncode}): {msg[-1] if msg else ''}")


class Runner:
    def which(self, name: str) -> str | None:
        return shutil.which(name)

    def run(self, argv: Sequence[str], *, input: str | None = None, timeout: float = 60,
            check: bool = False, env: dict | None = None) -> Result:
        full_env = None
        if env:
            full_env = dict(os.environ)
            full_env.update(env)
        try:
            p = subprocess.run(list(argv), input=input, capture_output=True, text=True,
                               timeout=timeout, env=full_env)
            res = Result(p.returncode, p.stdout, p.stderr)
        except FileNotFoundError:
            res = Result(127, "", f"commande introuvable: {argv[0]}")
        except subprocess.TimeoutExpired:
            res = Result(124, "", f"délai dépassé ({timeout}s): {argv[0]}")
        if check and not res.ok:
            raise CommandError(argv, res)
        return res

    def stream(self, argv: Sequence[str], on_line: Callable[[str], None], *,
               timeout: float = 3600, env: dict | None = None) -> Result:
        """Run a command, calling ``on_line`` for each output line."""
        full_env = dict(os.environ)
        if env:
            full_env.update(env)
        try:
            p = subprocess.Popen(list(argv), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 text=True, env=full_env, bufsize=1)
        except FileNotFoundError:
            return Result(127, "", f"commande introuvable: {argv[0]}")
        tail: list[str] = []
        for line in p.stdout or []:
            line = line.rstrip("\n")
            tail.append(line)
            del tail[:-50]
            on_line(line)
        try:
            rc = p.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            p.kill()
            rc = 124
        return Result(rc, "\n".join(tail), "")

    def spawn(self, argv: Sequence[str], *, env: dict | None = None) -> subprocess.Popen:
        full_env = dict(os.environ)
        if env:
            full_env.update(env)
        return subprocess.Popen(list(argv), env=full_env, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                start_new_session=True)


Handler = Callable[[list[str], str | None], Result]


@dataclass
class FakeRunner(Runner):
    """Scripted runner for tests: maps command prefixes to results."""

    handlers: list[tuple[tuple[str, ...], Handler | Result]] = field(default_factory=list)
    calls: list[list[str]] = field(default_factory=list)
    inputs: list[str | None] = field(default_factory=list)
    available: set[str] | None = None

    def on(self, prefix: Sequence[str], result: Handler | Result | str, rc: int = 0) -> FakeRunner:
        if isinstance(result, str):
            result = Result(rc, result, "")
        self.handlers.insert(0, (tuple(prefix), result))
        return self

    def which(self, name: str) -> str | None:
        if self.available is None or name in self.available:
            return f"/usr/bin/{name}"
        return None

    def _match(self, argv: list[str], input: str | None) -> Result:
        for prefix, res in self.handlers:
            if tuple(argv[: len(prefix)]) == prefix:
                return res(argv, input) if callable(res) else res
        return Result(0, "", "")

    def run(self, argv, *, input=None, timeout=60, check=False, env=None) -> Result:
        argv = list(argv)
        self.calls.append(argv)
        self.inputs.append(input)
        res = self._match(argv, input)
        if check and not res.ok:
            raise CommandError(argv, res)
        return res

    def stream(self, argv, on_line, *, timeout=3600, env=None) -> Result:
        res = self.run(argv)
        for line in res.stdout.splitlines():
            on_line(line)
        return res

    def spawn(self, argv, *, env=None):
        self.calls.append(list(argv))

        class _P:
            pid = 4242
            returncode = None

            def poll(self):
                return None

            def terminate(self):
                self.returncode = -15

            def kill(self):
                self.returncode = -9

            def wait(self, timeout=None):
                return self.returncode

        return _P()

    def called(self, *prefix: str) -> bool:
        return any(tuple(c[: len(prefix)]) == prefix for c in self.calls)


# Commands (by prefix) that only read state and are safe to run on a developer machine.
READ_ONLY_PREFIXES: tuple[tuple[str, ...], ...] = (
    ("lsblk",), ("findmnt",), ("lspci",), ("dpkg-query",), ("ip",), ("ss",), ("ping",), ("getent",),
    ("systemctl", "show"), ("systemctl", "is-active"), ("systemctl", "is-enabled"), ("journalctl",),
    ("nmcli", "-t", "-f"), ("nmcli", "-t", "device", "status"), ("flatpak", "list"), ("flatpak", "remotes"),
    ("apt", "list"), ("ssh-keygen", "-lf"), ("dumpe2fs", "-h"), ("avahi-browse",), ("df",), ("uname",),
)


class DevRunner(Runner):
    """Runner for ``nexora serve --dev``: read-only commands run for real,
    anything that could modify the developer's machine is refused."""

    def _allowed(self, argv: Sequence[str]) -> bool:
        argv = list(argv)
        return any(tuple(argv[: len(p)]) == p for p in READ_ONLY_PREFIXES)

    def run(self, argv, *, input=None, timeout=60, check=False, env=None) -> Result:
        if not self._allowed(argv):
            res = Result(1, "", f"mode développement : commande désactivée ({argv[0]})")
            if check:
                raise CommandError(argv, res)
            return res
        return super().run(argv, input=input, timeout=timeout, check=check, env=env)

    def stream(self, argv, on_line, *, timeout=3600, env=None) -> Result:
        if not self._allowed(argv):
            return Result(1, "", f"mode développement : commande désactivée ({argv[0]})")
        return super().stream(argv, on_line, timeout=timeout, env=env)

    def spawn(self, argv, *, env=None):
        raise CommandError(argv, Result(1, "", "mode développement : lancement désactivé"))
