import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import AuditEvent, User, UserSession

COOKIE = "faxwell_session"
_hasher = PasswordHasher()
_DUMMY_HASH = _hasher.hash(secrets.token_hex())


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def _sha(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def audit(db: Session, actor: str, action: str, document_id=None, **detail) -> AuditEvent:
    event = AuditEvent(actor=actor, action=action, document_id=document_id, detail=detail)
    db.add(event)
    return event


def login(db: Session, email: str, password: str) -> tuple[User, str]:
    email = email.strip().lower()
    recent_failures = db.scalar(
        select(func.count()).select_from(AuditEvent).where(
            AuditEvent.actor == email, AuditEvent.action == "login.failed",
            AuditEvent.at > datetime.now(UTC) - timedelta(minutes=15)))
    if recent_failures >= 10:
        raise HTTPException(429, "Too many failed sign-ins. Try again in 15 minutes.")
    user = db.scalar(select(User).where(User.email == email))
    try:
        # Verify against a dummy hash for unknown emails so timing doesn't reveal them.
        _hasher.verify(user.password_hash if user else _DUMMY_HASH, password)
        ok = user is not None
    except (VerificationError, InvalidHashError):
        ok = False
    if not ok:
        audit(db, email, "login.failed")
        db.commit()
        raise HTTPException(401, "Email or password is incorrect.")
    db.execute(delete(UserSession).where(UserSession.expires_at < datetime.now(UTC)))
    token = secrets.token_urlsafe(32)
    db.add(UserSession(token_hash=_sha(token), user_id=user.id,
                       expires_at=datetime.now(UTC) + timedelta(hours=get_settings().session_hours)))
    audit(db, user.email, "login")
    db.commit()
    return user, token


def logout(db: Session, token: str | None):
    if token and (session := db.get(UserSession, _sha(token))):
        db.delete(session)
        db.commit()


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(COOKIE)
    session = db.get(UserSession, _sha(token)) if token else None
    if not session or session.expires_at < datetime.now(UTC):
        raise HTTPException(401, "Sign in to continue.")
    # Browsers can't send this header cross-site without a CORS preflight, which we never allow.
    if request.method not in ("GET", "HEAD") and request.headers.get("x-requested-with") != "faxwell":
        raise HTTPException(403, "Missing request header.")
    return session.user


def reviewer(user: User = Depends(current_user)) -> User:
    if user.role not in ("reviewer", "admin"):
        raise HTTPException(403, "Your role can view documents but not change them.")
    return user


def admin(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(403, "Only admins can see this.")
    return user


def integration(authorization: str = Header("")) -> str:
    key = get_settings().integration_api_key
    if not key or not hmac.compare_digest(authorization.encode(), f"Bearer {key}".encode()):
        raise HTTPException(401, "Invalid API key.")
    return "integration"
