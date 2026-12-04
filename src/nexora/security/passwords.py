"""Password hashing with scrypt (memory-hard, Python standard library).

Format: ``scrypt$N$r$p$salt_b64$hash_b64``. Plain-text passwords are never
stored nor logged.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

N, R, P, DKLEN = 2**14, 8, 1, 32
MIN_PASSWORD = 8


class WeakPassword(ValueError):
    pass


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


def check_strength(password: str) -> None:
    if len(password) < MIN_PASSWORD:
        raise WeakPassword(f"le mot de passe doit contenir au moins {MIN_PASSWORD} caractères")
    if password.lower() in {"password", "motdepasse", "nexora123", "12345678", "azertyui", "qwertyui"}:
        raise WeakPassword("mot de passe trop courant")
    if len(set(password)) < 4:
        raise WeakPassword("mot de passe trop simple")


def check_pin(pin: str) -> None:
    if not pin.isdigit() or not (4 <= len(pin) <= 8):
        raise WeakPassword("le code PIN doit contenir 4 à 8 chiffres")
    if len(set(pin)) == 1 or pin in "0123456789" or pin in "9876543210":
        raise WeakPassword("code PIN trop simple")


def hash_secret(secret: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(secret.encode(), salt=salt, n=N, r=R, p=P, dklen=DKLEN)
    return f"scrypt${N}${R}${P}${_b64(salt)}${_b64(dk)}"


def verify_secret(secret: str, encoded: str | None) -> bool:
    if not encoded:
        return False
    try:
        algo, n, r, p, salt_b64, hash_b64 = encoded.split("$")
        if algo != "scrypt":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(hash_b64)
        dk = hashlib.scrypt(secret.encode(), salt=salt, n=int(n), r=int(r), p=int(p),
                            dklen=len(expected), maxmem=128 * 1024 * 1024)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(dk, expected)


# Used to equalise timing when the username does not exist.
_DUMMY_HASH = hash_secret(secrets.token_hex(8))


def dummy_verify(secret: str) -> None:
    verify_secret(secret, _DUMMY_HASH)
