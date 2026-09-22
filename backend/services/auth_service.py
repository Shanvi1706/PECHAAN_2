"""
auth_service.py — Check In/Check Out feature: PECHAAN 2's first real
backend-verified authentication primitive.

Before this, "role" was a plain localStorage string on the frontend,
never sent to or checked by the backend — every "superadmin-facing"
endpoint in this app accepted changes from anyone. Scoped deliberately
narrow, per the user's own choice: this session mechanism exists so the
NEW attendance-window config endpoint can genuinely enforce
superadmin-only, server-side. Every other existing page's login UI and
role-gating behavior is unchanged — this does not retrofit the other
pre-existing "superadmin" endpoints (admin-features, attendance-settings,
runtime mode), which remain a disclosed, separate gap.

Credentials are verified against env vars, defaulting to the exact
values already hardcoded in frontend/src/views/Login.jsx today — so
default behavior is unchanged, but the source of truth is now
server-configurable rather than only living in the shipped JS bundle.

Sessions are persisted to the AuthSession table (survives a backend
restart — appropriate for a kiosk deployment that shouldn't force
superadmin re-login just because the service restarted) rather than an
in-memory dict, mirroring this codebase's own "durable over convenient"
persistence choices elsewhere (RuntimeManager, config._runtime, etc).
"""
import datetime
import hashlib
import os
import secrets
from typing import Optional

from fastapi import Header, HTTPException

from ..config import logger
from ..database import SessionLocal
from ..models import AuthSession

_SESSION_LIFETIME_HOURS = 12


def _require_env(name: str) -> str:
    """No hardcoded fallback — an unset credential env var fails backend
    startup immediately instead of silently authenticating against a
    weak, publicly-known default."""
    value = os.getenv(name)
    if not value:
        raise RuntimeError(
            f'{name} environment variable is not set. Refusing to start with a '
            f'default credential — set {name} before starting the backend.'
        )
    return value


_CREDENTIALS = {
    _require_env('SUPERADMIN_USERNAME'): {
        'password': _require_env('SUPERADMIN_PASSWORD'),
        'role': 'superadmin',
    },
    _require_env('ADMIN_USERNAME'): {
        'password': _require_env('ADMIN_PASSWORD'),
        'role': 'admin',
    },
}


def authenticate(username: str, password: str) -> Optional[str]:
    """Verifies credentials server-side. Returns the role on success,
    None on failure — never raises, so callers control the HTTP response."""
    entry = _CREDENTIALS.get(username)
    if entry is None or not secrets.compare_digest(entry['password'], password):
        return None
    return entry['role']


def _hash_token(token: str) -> str:
    """SHA-256 hex digest of a session token — only this hash is ever
    persisted to AuthSession.token, so a database read/leak doesn't hand
    out a directly-usable session token. The value returned to the client
    (and the Authorization: Bearer header it sends back) is always the
    original, unhashed token; callers hash it here only to look it up."""
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(username: str, role: str) -> str:
    token = secrets.token_urlsafe(32)
    now = datetime.datetime.utcnow()
    db = SessionLocal()
    try:
        db.add(AuthSession(
            token=_hash_token(token), username=username, role=role,
            created_at=now, expires_at=now + datetime.timedelta(hours=_SESSION_LIFETIME_HOURS),
        ))
        db.commit()
    finally:
        db.close()
    return token


def revoke_session(token: str) -> None:
    if not token:
        return
    db = SessionLocal()
    try:
        row = db.query(AuthSession).filter(AuthSession.token == _hash_token(token)).first()
        if row is not None and row.revoked_at is None:
            row.revoked_at = datetime.datetime.utcnow()
            db.commit()
    finally:
        db.close()


def get_session(token: str) -> Optional[dict]:
    """Returns {'username', 'role'} for a valid, unexpired, unrevoked
    token, else None."""
    if not token:
        return None
    db = SessionLocal()
    try:
        row = db.query(AuthSession).filter(AuthSession.token == _hash_token(token)).first()
        if row is None:
            return None
        if row.revoked_at is not None:
            return None
        if row.expires_at < datetime.datetime.utcnow():
            return None
        return {'username': row.username, 'role': row.role}
    finally:
        db.close()


def _extract_bearer_token(authorization: Optional[str]) -> Optional[str]:
    if not authorization:
        return None
    parts = authorization.split(' ', 1)
    if len(parts) == 2 and parts[0].lower() == 'bearer':
        return parts[1].strip()
    return None


def require_role(required_role: str):
    """FastAPI dependency factory. 401 when no valid session, 403 when
    the session's role doesn't satisfy `required_role`. A normal user
    (or a plain curl with no token) calling a route guarded by this gets
    a real, server-enforced rejection — not just a hidden frontend button."""

    def _dependency(authorization: Optional[str] = Header(None)) -> dict:
        token = _extract_bearer_token(authorization)
        session = get_session(token)
        if session is None:
            raise HTTPException(status_code=401, detail='Not authenticated')
        if session['role'] != required_role:
            logger.warning(
                f"auth: {session['username']!r} (role={session['role']!r}) denied "
                f"access requiring role={required_role!r}"
            )
            raise HTTPException(status_code=403, detail='Insufficient permissions')
        return session

    return _dependency
