"""Display (xrandr) and audio (PipeWire/wpctl) control for the player session.

Pure parsers are kept separate from command execution so they can be tested
without an X server or a sound card.
"""
from __future__ import annotations

import re
import subprocess

MODE_RE = re.compile(r"^\d{3,5}x\d{3,5}$")
OUTPUT_RE = re.compile(r"^[A-Za-z0-9_.-]{1,32}$")
SINK = "@DEFAULT_AUDIO_SINK@"
MAX_VOLUME = 150


class MediaError(Exception):
    pass


def parse_xrandr(text: str) -> list[dict]:
    outputs: list[dict] = []
    cur: dict | None = None
    for line in text.splitlines():
        if not line.startswith((" ", "\t")):
            parts = line.split()
            cur = None
            if len(parts) >= 2 and parts[1] == "connected":
                cur = {"name": parts[0], "primary": "primary" in parts, "modes": [], "current": None, "rates": {}}
                outputs.append(cur)
            continue
        if cur is None:
            continue
        parts = line.split()
        if not parts or not MODE_RE.match(parts[0]):
            continue
        mode = parts[0]
        if mode not in cur["modes"]:
            cur["modes"].append(mode)
        rates = [r.rstrip("*+") for r in parts[1:] if re.match(r"^\d+\.\d+[*+]*$", r)]
        cur["rates"][mode] = rates
        if any("*" in r for r in parts[1:]):
            cur["current"] = mode
    return outputs


def parse_wpctl_volume(text: str) -> dict:
    m = re.search(r"Volume:\s*([0-9.]+)", text)
    if not m:
        raise MediaError("volume illisible")
    return {"volume": round(float(m.group(1)) * 100), "muted": "[MUTED]" in text}


def parse_wpctl_inspect(text: str) -> str | None:
    for key in ("node.description", "node.nick", "node.name"):
        m = re.search(rf'{re.escape(key)}\s*=\s*"([^"]*)"', text)
        if m:
            return m.group(1)
    return None


def _run(argv: list[str], timeout: float = 10) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError as e:
        raise MediaError(f"{argv[0]} introuvable") from e
    except subprocess.TimeoutExpired as e:
        raise MediaError(f"{argv[0]} ne répond pas") from e


def display_status() -> dict:
    res = _run(["xrandr", "--query"])
    if res.returncode != 0:
        raise MediaError("affichage inaccessible : " + res.stderr.strip()[:200])
    return {"outputs": parse_xrandr(res.stdout)}


def set_display(output: str, mode: str) -> dict:
    if not OUTPUT_RE.match(output or "") or not MODE_RE.match(mode or ""):
        raise MediaError("sortie ou résolution invalide")
    known = {o["name"]: o for o in display_status()["outputs"]}
    if output not in known or mode not in known[output]["modes"]:
        raise MediaError("résolution non prise en charge par cet écran")
    res = _run(["xrandr", "--output", output, "--mode", mode])
    if res.returncode != 0:
        raise MediaError("échec du changement de résolution : " + res.stderr.strip()[:200])
    return display_status()


def audio_status() -> dict:
    res = _run(["wpctl", "get-volume", SINK])
    if res.returncode != 0:
        raise MediaError("aucune sortie audio détectée")
    out = parse_wpctl_volume(res.stdout)
    info = _run(["wpctl", "inspect", SINK])
    out["sink"] = parse_wpctl_inspect(info.stdout) if info.returncode == 0 else None
    return out


def set_audio(volume: int | None = None, muted: bool | None = None) -> dict:
    if volume is not None:
        if not isinstance(volume, int) or not 0 <= volume <= MAX_VOLUME:
            raise MediaError("volume invalide")
        _run(["wpctl", "set-volume", SINK, f"{volume / 100:.2f}"])
    if muted is not None:
        _run(["wpctl", "set-mute", SINK, "1" if muted else "0"])
    return audio_status()
