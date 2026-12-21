"""
PayGuard Backend – Security Utilities
======================================
JWT token creation/verification, password hashing, token hashing,
and rate limiter configuration.
"""

import hashlib
import socket
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional
from urllib.parse import urlparse

import bcrypt
from jose import JWTError, jwt
from slowapi import Limiter
from slowapi.util import get_remote_address

from src.core.config import get_settings

settings = get_settings()


def _resolve_limiter_storage_uri(redis_url: str) -> Optional[str]:
    """
    Use Redis for rate limiting only if the configured URL is reachable;
    otherwise fall back safely to in-memory storage without crashing startup.
    """
    if not redis_url or not redis_url.startswith(("redis://", "rediss://")):
        return None
    try:
        parsed = urlparse(redis_url)
        host = parsed.hostname
        port = parsed.port or 6379
        if not host:
            return None
        with socket.create_connection((host, port), timeout=0.3):
            pass
        # Also confirm the redis client library is importable before enabling
        import redis  # noqa: F401
        return redis_url
    except Exception:
        return None


_storage_uri = _resolve_limiter_storage_uri(settings.REDIS_URL)
_limiter_kwargs = {
    "key_func": get_remote_address,
    "default_limits": [settings.RATE_LIMIT],
}
if _storage_uri:
    _limiter_kwargs["storage_uri"] = _storage_uri

limiter = Limiter(**_limiter_kwargs)


# ── Password Hashing ────────────────────────────────────────────────

def hash_password(password: str) -> str:
    """Hash a plaintext password using bcrypt (safely truncated to 72 UTF-8 bytes)."""
    password_bytes = password.encode("utf-8")[:72]
    salt = bcrypt.gensalt()
    hashed = bcrypt.hashpw(password_bytes, salt)
    return hashed.decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against a bcrypt hash (72 UTF-8 byte limit)."""
    password_bytes = plain_password.encode("utf-8")[:72]
    hash_bytes = hashed_password.encode("utf-8")
    try:
        return bcrypt.checkpw(password_bytes, hash_bytes)
    except ValueError:
        return False


def hash_token(token: str) -> str:
    """Return a SHA-256 hex digest for storing JWTs safely in the database."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


# ── JWT Tokens ──────────────────────────────────────────────────────

def create_access_token(
    data: dict,
    expires_delta: Optional[timedelta] = None,
) -> str:
    """
    Create a signed JWT access token with exp, iat, jti, and type claims.

    Args:
        data: Payload to encode (typically {"sub": user_id, "role": role}).
        expires_delta: Custom expiry. Defaults to settings.ACCESS_TOKEN_EXPIRE_MINUTES.

    Returns:
        Encoded JWT string.
    """
    to_encode = data.copy()
    now = datetime.now(timezone.utc)
    expire = now + (
        expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    to_encode.update({
        "exp": expire,
        "iat": int(now.timestamp()),
        "jti": uuid.uuid4().hex,
        "type": "access",
    })
    return jwt.encode(to_encode, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def create_refresh_token(data: dict) -> str:
    """
    Create a signed JWT refresh token with a longer expiry, iat, jti, and type claims.
    """
    to_encode = data.copy()
    now = datetime.now(timezone.utc)
    expire = now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    to_encode.update({
        "exp": expire,
        "iat": int(now.timestamp()),
        "jti": uuid.uuid4().hex,
        "type": "refresh",
    })
    return jwt.encode(to_encode, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_token(token: str) -> Optional[dict]:
    """
    Decode and verify a JWT token.

    Returns:
        Token payload if valid, None if invalid or expired.
    """
    try:
        payload = jwt.decode(
            token,
            settings.JWT_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
        )
        return payload
    except JWTError:
        return None


def verify_access_token(token: str) -> Optional[dict]:
    """Verify an access token and return its payload."""
    payload = decode_token(token)
    if payload and payload.get("type") == "access":
        return payload
    return None


def verify_refresh_token(token: str) -> Optional[dict]:
    """Verify a refresh token and return its payload."""
    payload = decode_token(token)
    if payload and payload.get("type") == "refresh":
        return payload
    return None
