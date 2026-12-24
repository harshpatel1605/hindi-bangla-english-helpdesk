"""Authentication, password hashing, and role-based access control."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time

from fastapi import HTTPException, Request

SESSION_COOKIE = "cehpoint_session"
SESSION_TTL_SECONDS = 60 * 60 * 12  # 12 hours
_EPHEMERAL_SECRET = secrets.token_hex(32)


def _get_session_secret() -> bytes:
    secret = os.environ.get("HELPDESK_SESSION_SECRET") or _EPHEMERAL_SECRET
    return secret.encode("utf-8")


def hash_password(password: str) -> str:
    """Hash a password with PBKDF2-HMAC-SHA256 and a random 16-byte salt."""
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000)
    return f"pbkdf2_sha256${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2 hash."""
    try:
        algo, salt_hex, dk_hex = stored_hash.split("$", 2)
        if algo != "pbkdf2_sha256":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(dk_hex)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000)
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def create_session_token(user: dict[str, object]) -> str:
    """Create a signed session token for an authenticated user."""
    payload = {
        "id": user["id"],
        "username": user["username"],
        "display_name": user["display_name"],
        "role": user["role"],
        "exp": int(time.time()) + SESSION_TTL_SECONDS,
    }
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    b64 = base64.urlsafe_b64encode(raw).decode("ascii")
    sig = hmac.new(_get_session_secret(), b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{b64}.{sig}"


def decode_session_token(token: str | None) -> dict[str, object] | None:
    """Verify and decode a signed session token."""
    if not token or "." not in token:
        return None
    try:
        b64, sig = token.rsplit(".", 1)
        expected_sig = hmac.new(_get_session_secret(), b64.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected_sig):
            return None
        payload = json.loads(base64.urlsafe_b64decode(b64.encode("ascii")).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return payload
    except (ValueError, TypeError, json.JSONDecodeError):
        return None


def get_current_user(request: Request) -> dict[str, object] | None:
    """Extract authenticated user from session cookie if valid."""
    token = request.cookies.get(SESSION_COOKIE)
    return decode_session_token(token)


def require_user(request: Request) -> dict[str, object]:
    """Require any authenticated agent or admin."""
    user = get_current_user(request)
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required.")
    return user


def require_admin(request: Request) -> dict[str, object]:
    """Require an authenticated admin user."""
    user = require_user(request)
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admin role required.")
    return user


def authenticate_user(conn: sqlite3.Connection, username: str, password: str) -> dict[str, object] | None:
    """Look up an active user and verify their password."""
    row = conn.execute(
        "SELECT id, username, display_name, password_hash, role, is_active FROM users WHERE username = ?",
        (username.strip(),),
    ).fetchone()
    if row is None or not row["is_active"]:
        return None
    if not verify_password(password, str(row["password_hash"])):
        return None
    return {
        "id": int(row["id"]),
        "username": str(row["username"]),
        "display_name": str(row["display_name"]),
        "role": str(row["role"]),
    }


def ensure_user(
    conn: sqlite3.Connection,
    username: str,
    display_name: str,
    password: str,
    role: str = "agent",
) -> None:
    """Create a user if username does not exist yet."""
    existing = conn.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()
    if existing is None:
        conn.execute(
            """
            INSERT INTO users (username, display_name, password_hash, role)
            VALUES (?, ?, ?, ?)
            """,
            (username, display_name, hash_password(password), role),
        )
