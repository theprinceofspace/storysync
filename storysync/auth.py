"""The StorySync page password and sign-in sessions."""

import hashlib
import hmac
import secrets
import time

SESSION_DAYS = 30
_failures: dict = {}   # ip -> [timestamps]


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 240_000).hex()
    return f"pbkdf2${salt}${digest}"


def check_password(password: str, stored: str) -> bool:
    try:
        _, salt, digest = stored.split("$", 2)
    except (ValueError, AttributeError):
        return False
    test = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 240_000).hex()
    return hmac.compare_digest(test, digest)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_session(settings: dict) -> str:
    token = secrets.token_urlsafe(32)
    sessions = {k: v for k, v in settings.get("sessions", {}).items() if v > time.time()}
    sessions[_token_hash(token)] = time.time() + SESSION_DAYS * 86400
    settings["sessions"] = sessions
    return token


def valid_session(settings: dict, token: str) -> bool:
    if not token:
        return False
    expiry = settings.get("sessions", {}).get(_token_hash(token))
    return bool(expiry and expiry > time.time())


def end_session(settings: dict, token: str):
    settings.get("sessions", {}).pop(_token_hash(token or ""), None)


def blocked(ip: str) -> bool:
    recent = [t for t in _failures.get(ip, []) if t > time.time() - 900]
    _failures[ip] = recent
    return len(recent) >= 10


def failed(ip: str):
    _failures.setdefault(ip, []).append(time.time())
