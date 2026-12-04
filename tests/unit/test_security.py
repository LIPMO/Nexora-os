import pytest

from nexora.db import Database
from nexora.security import passwords
from nexora.security.auth import AuthError, AuthService, Principal
from nexora.security.netpolicy import is_local_network, is_loopback


class Clock:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t


@pytest.fixture
def auth():
    clock = Clock()
    a = AuthService(Database(":memory:"), clock=clock)
    a.clock_obj = clock
    return a


def test_hash_roundtrip_and_no_plaintext():
    h = passwords.hash_secret("Correct-Horse-9")
    assert h.startswith("scrypt$") and "Correct-Horse-9" not in h
    assert passwords.verify_secret("Correct-Horse-9", h)
    assert not passwords.verify_secret("wrong", h)
    assert not passwords.verify_secret("x", "garbage")
    assert passwords.hash_secret("same") != passwords.hash_secret("same")  # salted


@pytest.mark.parametrize("pw", ["short", "password", "aaaaaaaaaa"])
def test_weak_passwords_rejected(pw):
    with pytest.raises(passwords.WeakPassword):
        passwords.check_strength(pw)


@pytest.mark.parametrize("pin", ["123", "1111", "1234", "abcd", "123456789"])
def test_weak_pins_rejected(pin):
    with pytest.raises(passwords.WeakPassword):
        passwords.check_pin(pin)


def test_login_logout_and_session_expiry(auth):
    auth.create_user("admin", "Sup3r-Secret", "admin", "2580")
    token, p = auth.login("admin", "Sup3r-Secret", "192.168.1.2")
    assert p.role == "admin" and auth.authenticate(token).username == "admin"
    auth.clock_obj.t += 31 * 60  # idle timeout
    assert auth.authenticate(token) is None
    token, p = auth.login("admin", "Sup3r-Secret", "192.168.1.2")
    auth.logout(p.token_hash)
    assert auth.authenticate(token) is None


def test_bruteforce_lockout(auth):
    auth.create_user("admin", "Sup3r-Secret", "admin")
    for _ in range(5):
        with pytest.raises(AuthError):
            auth.login("admin", "bad-password", "10.0.0.9")
    with pytest.raises(AuthError) as e:
        auth.login("admin", "Sup3r-Secret", "10.0.0.9")
    assert e.value.status == 429 and e.value.retry_after
    auth.clock_obj.t += 3600
    token, _ = auth.login("admin", "Sup3r-Secret", "10.0.0.9")
    assert token


def test_pin_elevation_is_short_lived(auth):
    auth.create_user("admin", "Sup3r-Secret", "admin", "2580")
    with pytest.raises(AuthError):
        auth.elevate_with_pin("0000", "127.0.0.1")
    token, p = auth.elevate_with_pin("2580", "127.0.0.1")
    assert p.elevated and p.can("admin")
    auth.clock_obj.t += 11 * 60
    assert auth.authenticate(token) is None


def test_cannot_delete_last_admin(auth):
    auth.create_user("admin", "Sup3r-Secret", "admin")
    with pytest.raises(AuthError):
        auth.delete_user("admin")


def test_change_password_revokes_sessions(auth):
    auth.create_user("admin", "Sup3r-Secret", "admin")
    token, _ = auth.login("admin", "Sup3r-Secret", "192.168.1.2")
    auth.change_password("admin", "Sup3r-Secret", "N3w-Passphrase")
    assert auth.authenticate(token) is None
    assert auth.login("admin", "N3w-Passphrase", "192.168.1.2")[0]


def test_permissions():
    assert not Principal("v", "viewer").can("power")
    assert Principal("console", "console").can("play")
    assert not Principal("console", "console").can("admin")
    assert Principal("a", "admin").can("services")


@pytest.mark.parametrize("ip,expected", [("192.168.1.4", True), ("10.1.2.3", True), ("172.20.0.1", True),
                                         ("127.0.0.1", True), ("fe80::1", True), ("fd00::5", True),
                                         ("8.8.8.8", False), ("2001:4860::1", False), ("::ffff:192.168.0.3", True),
                                         ("bogus", False)])
def test_lan_policy(ip, expected):
    assert is_local_network(ip) is expected


def test_loopback():
    assert is_loopback("127.0.0.1") and is_loopback("::1") and not is_loopback("192.168.1.1")
