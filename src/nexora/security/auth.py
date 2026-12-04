"""Accounts, expiring sessions, brute-force protection and permissions."""
from __future__ import annotations

import hashlib
import re
import secrets
import time
from dataclasses import dataclass

from ..db import Database
from . import passwords

SESSION_MAX_AGE = 12 * 3600       # absolute lifetime
SESSION_IDLE = 30 * 60            # idle timeout
ELEVATION_MAX_AGE = 10 * 60       # console admin elevation
MAX_FAILURES = 5
FAILURE_WINDOW = 15 * 60
LOCK_BASE = 60                    # first lock 1 min, doubles up to LOCK_MAX
LOCK_MAX = 60 * 60

USERNAME_RE = re.compile(r"^[a-z][a-z0-9_.-]{2,31}$")

# Permission model -------------------------------------------------------------
# console: the local TV interface (loopback only).
# viewer : remote read-only dashboard account.
# admin  : full administration.
PERMISSIONS: dict[str, set[str]] = {
    "viewer": {"read"},
    "console": {"read", "play", "store.install", "network.manage", "power", "settings.personal"},
    "admin": {"read", "play", "store.install", "network.manage", "power", "settings.personal",
              "admin", "logs", "backup", "users", "services"},
}


class AuthError(Exception):
    def __init__(self, message: str, status: int = 401, retry_after: int | None = None):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after


@dataclass
class Principal:
    username: str
    role: str
    user_id: int | None = None
    token_hash: str | None = None
    elevated: bool = False

    def can(self, perm: str) -> bool:
        role = "admin" if self.elevated else self.role
        return perm in PERMISSIONS.get(role, set())

    def to_dict(self) -> dict:
        return {"username": self.username, "role": "admin" if self.elevated else self.role,
                "elevated": self.elevated,
                "permissions": sorted(PERMISSIONS.get("admin" if self.elevated else self.role, set()))}


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class AuthService:
    def __init__(self, db: Database, clock=time.time):
        self.db = db
        self.clock = clock

    # --- accounts -----------------------------------------------------------
    def has_admin(self) -> bool:
        return self.db.one("SELECT 1 AS x FROM users WHERE role='admin' AND disabled=0") is not None

    def create_user(self, username: str, password: str, role: str = "admin", pin: str | None = None) -> int:
        username = username.strip().lower()
        if not USERNAME_RE.match(username):
            raise AuthError("nom d'utilisateur invalide (3-32 caractères, minuscules, chiffres, . _ -)", 400)
        if role not in ("admin", "viewer"):
            raise AuthError("rôle invalide", 400)
        try:
            passwords.check_strength(password)
            if pin is not None:
                passwords.check_pin(pin)
        except passwords.WeakPassword as e:
            raise AuthError(str(e), 400) from e
        if self.db.one("SELECT 1 AS x FROM users WHERE username=?", (username,)):
            raise AuthError("cet utilisateur existe déjà", 409)
        cur = self.db.execute(
            "INSERT INTO users (username, pw_hash, pin_hash, role, created) VALUES (?,?,?,?,?)",
            (username, passwords.hash_secret(password), passwords.hash_secret(pin) if pin else None,
             role, self.clock()))
        self.db.log_event("security", f"compte créé: {username} ({role})")
        return int(cur.lastrowid)

    def list_users(self) -> list[dict]:
        return self.db.query("SELECT id, username, role, created, disabled, pin_hash IS NOT NULL AS has_pin FROM users ORDER BY id")

    def delete_user(self, username: str) -> None:
        user = self.db.one("SELECT * FROM users WHERE username=?", (username,))
        if not user:
            raise AuthError("utilisateur inconnu", 404)
        if user["role"] == "admin":
            n = self.db.one("SELECT COUNT(*) AS n FROM users WHERE role='admin' AND disabled=0")["n"]
            if n <= 1:
                raise AuthError("impossible de supprimer le dernier administrateur", 400)
        self.db.execute("DELETE FROM users WHERE id=?", (user["id"],))
        self.db.log_event("security", f"compte supprimé: {username}")

    def change_password(self, username: str, old: str, new: str) -> None:
        user = self.db.one("SELECT * FROM users WHERE username=?", (username,))
        if not user or not passwords.verify_secret(old, user["pw_hash"]):
            raise AuthError("mot de passe actuel incorrect", 403)
        try:
            passwords.check_strength(new)
        except passwords.WeakPassword as e:
            raise AuthError(str(e), 400) from e
        self.db.execute("UPDATE users SET pw_hash=? WHERE id=?", (passwords.hash_secret(new), user["id"]))
        # Invalidate every other session of this user.
        self.db.execute("DELETE FROM sessions WHERE user_id=?", (user["id"],))
        self.db.log_event("security", f"mot de passe modifié: {username}")

    def set_pin(self, username: str, pin: str) -> None:
        try:
            passwords.check_pin(pin)
        except passwords.WeakPassword as e:
            raise AuthError(str(e), 400) from e
        self.db.execute("UPDATE users SET pin_hash=? WHERE username=?", (passwords.hash_secret(pin), username))

    # --- brute-force protection ----------------------------------------------
    def _check_lock(self, key: str) -> None:
        row = self.db.one("SELECT * FROM login_attempts WHERE key=?", (key,))
        now = self.clock()
        if row and row["locked_until"] > now:
            raise AuthError("trop de tentatives, réessayez plus tard", 429, int(row["locked_until"] - now) + 1)

    def _record_failure(self, key: str) -> None:
        now = self.clock()
        row = self.db.one("SELECT * FROM login_attempts WHERE key=?", (key,))
        if not row or now - row["first_failure"] > FAILURE_WINDOW:
            self.db.execute("INSERT OR REPLACE INTO login_attempts (key, failures, first_failure, locked_until) VALUES (?,?,?,0)",
                            (key, 1, now))
            return
        failures = row["failures"] + 1
        locked_until = 0.0
        if failures >= MAX_FAILURES:
            lock = min(LOCK_BASE * 2 ** (failures - MAX_FAILURES), LOCK_MAX)
            locked_until = now + lock
        self.db.execute("UPDATE login_attempts SET failures=?, locked_until=? WHERE key=?", (failures, locked_until, key))

    def _clear_failures(self, *keys: str) -> None:
        for k in keys:
            self.db.execute("DELETE FROM login_attempts WHERE key=?", (k,))

    # --- sessions -------------------------------------------------------------
    def login(self, username: str, password: str, ip: str, origin: str = "admin") -> tuple[str, Principal]:
        username = (username or "").strip().lower()
        keys = (f"ip:{ip}", f"user:{username}")
        for k in keys:
            self._check_lock(k)
        user = self.db.one("SELECT * FROM users WHERE username=? AND disabled=0", (username,))
        if user is None:
            passwords.dummy_verify(password or "")
            ok = False
        else:
            ok = passwords.verify_secret(password or "", user["pw_hash"])
        if not ok:
            for k in keys:
                self._record_failure(k)
            self.db.log_event("security", f"échec de connexion pour '{username[:32]}' depuis {ip}", "warning")
            raise AuthError("identifiants incorrects")
        self._clear_failures(*keys)
        token = secrets.token_urlsafe(32)
        now = self.clock()
        max_age = ELEVATION_MAX_AGE if origin == "console" else SESSION_MAX_AGE
        self.db.execute(
            "INSERT INTO sessions (token_hash, user_id, created, last_seen, expires, ip, origin) VALUES (?,?,?,?,?,?,?)",
            (_token_hash(token), user["id"], now, now, now + max_age, ip, origin))
        self.db.log_event("security", f"connexion de {username} depuis {ip} ({origin})", actor=username)
        self.purge_expired()
        return token, Principal(user["username"], user["role"], user["id"], _token_hash(token),
                                elevated=origin == "console" and user["role"] == "admin")

    def elevate_with_pin(self, pin: str, ip: str) -> tuple[str, Principal]:
        """Console-only: unlock administration with an admin PIN."""
        key = f"pin:{ip}"
        self._check_lock(key)
        for user in self.db.query("SELECT * FROM users WHERE role='admin' AND disabled=0 AND pin_hash IS NOT NULL"):
            if passwords.verify_secret(pin, user["pin_hash"]):
                self._clear_failures(key)
                token = secrets.token_urlsafe(32)
                now = self.clock()
                self.db.execute(
                    "INSERT INTO sessions (token_hash, user_id, created, last_seen, expires, ip, origin) VALUES (?,?,?,?,?,?,?)",
                    (_token_hash(token), user["id"], now, now, now + ELEVATION_MAX_AGE, ip, "console"))
                self.db.log_event("security", f"administration déverrouillée sur la console ({user['username']})",
                                  actor=user["username"])
                return token, Principal(user["username"], "admin", user["id"], _token_hash(token), elevated=True)
        self._record_failure(key)
        self.db.log_event("security", "code PIN administrateur incorrect sur la console", "warning")
        raise AuthError("code PIN incorrect")

    def authenticate(self, token: str | None) -> Principal | None:
        if not token:
            return None
        th = _token_hash(token)
        row = self.db.one(
            "SELECT s.*, u.username, u.role, u.disabled FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=?",
            (th,))
        now = self.clock()
        if not row or row["disabled"]:
            return None
        idle = ELEVATION_MAX_AGE if row["origin"] == "console" else SESSION_IDLE
        if row["expires"] < now or now - row["last_seen"] > idle:
            self.db.execute("DELETE FROM sessions WHERE token_hash=?", (th,))
            return None
        self.db.execute("UPDATE sessions SET last_seen=? WHERE token_hash=?", (now, th))
        return Principal(row["username"], row["role"], row["user_id"], th,
                         elevated=row["origin"] == "console" and row["role"] == "admin")

    def logout(self, token_hash: str) -> None:
        self.db.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash,))

    def purge_expired(self) -> None:
        now = self.clock()
        self.db.execute("DELETE FROM sessions WHERE expires < ? OR last_seen < ?", (now, now - SESSION_IDLE - ELEVATION_MAX_AGE))

    def active_sessions(self) -> list[dict]:
        self.purge_expired()
        return self.db.query(
            "SELECT u.username, s.created, s.last_seen, s.expires, s.ip, s.origin FROM sessions s JOIN users u ON u.id=s.user_id ORDER BY s.last_seen DESC")
