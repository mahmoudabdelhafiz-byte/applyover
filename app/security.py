"""Passwords, tokens, signed links and at-rest encryption for CVs and API keys."""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
import secrets
import time

from cryptography.fernet import Fernet, InvalidToken

from .settings import env

log = logging.getLogger("security")
_ITER = 310_000


def hash_password(pw: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, _ITER)
    return f"pbkdf2${_ITER}${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(pw: str, stored: str | None) -> bool:
    try:
        _, it, salt, dk = (stored or "").split("$")
        calc = hashlib.pbkdf2_hmac("sha256", pw.encode(), base64.b64decode(salt), int(it))
        return hmac.compare_digest(calc, base64.b64decode(dk))
    except (ValueError, TypeError):
        return False


def new_token(n: int = 32) -> str:
    return secrets.token_urlsafe(n)


def sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def _secret() -> bytes:
    s = env("SECRET_KEY")
    if not s:
        log.warning("SECRET_KEY is not set — using an insecure development key")
        s = "dev-insecure-secret-change-me"
    return s.encode()


# ---------- signed, expiring links (email verification, password reset, unsubscribe) ----------
def sign(purpose: str, value: str, ttl_seconds: int | None = None) -> str:
    exp = str(int(time.time()) + ttl_seconds) if ttl_seconds else "0"
    payload = f"{purpose}|{value}|{exp}"
    sig = hmac.new(_secret(), payload.encode(), hashlib.sha256).hexdigest()[:32]
    return base64.urlsafe_b64encode(f"{value}|{exp}|{sig}".encode()).decode().rstrip("=")


def unsign(purpose: str, token: str) -> str | None:
    try:
        raw = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4)).decode()
        value, exp, sig = raw.rsplit("|", 2)
    except Exception:  # noqa: BLE001
        return None
    good = hmac.new(_secret(), f"{purpose}|{value}|{exp}".encode(), hashlib.sha256).hexdigest()[:32]
    if not hmac.compare_digest(sig, good):
        return None
    if exp != "0" and int(exp) < time.time():
        return None
    return value


# ---------- encryption at rest ----------
_fernet: Fernet | None = None


def fernet() -> Fernet:
    global _fernet
    if _fernet is None:
        key = env("ENCRYPTION_KEY")
        if not key:
            log.warning("ENCRYPTION_KEY not set — deriving one from SECRET_KEY")
            key = base64.urlsafe_b64encode(hashlib.sha256(_secret() + b"enc").digest()).decode()
        _fernet = Fernet(key.encode())
    return _fernet


def encrypt_bytes(b: bytes) -> bytes:
    return fernet().encrypt(b)


def decrypt_bytes(b: bytes) -> bytes:
    return fernet().decrypt(b)


def encrypt_str(s: str | None) -> str | None:
    return None if s is None else fernet().encrypt(s.encode()).decode()


def decrypt_str(s: str | None) -> str:
    if not s:
        return ""
    try:
        return fernet().decrypt(s.encode()).decode()
    except InvalidToken:
        log.error("could not decrypt a value — was ENCRYPTION_KEY changed?")
        return ""
