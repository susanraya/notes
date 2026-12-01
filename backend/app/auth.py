"""Sign-in: an email and a password in, a bearer token out.

Part of the scaffold's test kit, so the seed script, the signed-in test client and the
smoke check have a real login from the first commit. The frontend and the API are on
different origins once deployed, so the token travels in the response body and comes back
as `Authorization: Bearer <token>`, never as a cookie.

JWT_SECRET_KEY signs the tokens. Without it (local runs, tests) a random key is made per
process, so tokens stop working on restart: fine anywhere except a deployed app, where the
platform always sets it.
"""

import os
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any
from uuid import uuid4

import bcrypt
import jwt
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api_model import ApiModel
from app.database import get_db
from app.errors import SESSION_EXPIRED, WRONG_CREDENTIALS
from app.models import Session as SessionModel
from app.models import User

ADMIN_ROLE = "admin"
USER_ROLE = "user"
TOKEN_LIFETIME = timedelta(hours=12)
# AC-008 (US-003): how long a session may sit untouched before it needs a fresh sign-in,
# on top of (never past) its absolute TOKEN_LIFETIME.
SESSION_INACTIVITY_TIMEOUT = timedelta(minutes=30)

_ALGORITHM = "HS256"
_SECRET = os.getenv("JWT_SECRET_KEY") or secrets.token_urlsafe(32)
_bearer = HTTPBearer(auto_error=False)
# The users table may come from the approved data model, so its key is read, not assumed:
# an integer key is made by the database, a text key here.
_KEY_COLUMN = User.__mapper__.primary_key[0]
_KEY = User.__mapper__.get_property_by_column(_KEY_COLUMN).key

router = APIRouter(prefix="/auth", tags=["Auth"])


class LoginRequest(ApiModel):
    email: str
    password: str


class LoginResponse(ApiModel):
    # "token", not "access_token": one word reads the same in camelCase, and it is a name
    # the platform's smoke check looks for.
    token: str


class CurrentUser(ApiModel):
    id: str
    email: str
    role: str


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), hashed.encode())
    except ValueError:  # not a bcrypt hash
        return False


def find_user(session: Session, email: str) -> User | None:
    return session.scalars(select(User).where(User.email == email)).first()


def ensure_user(session: Session, *, email: str, password: str, role: str) -> bool:
    """Create the user unless one with this email exists. True when it was created."""
    if find_user(session, email) is not None:
        return False
    values: dict[str, Any] = {
        "email": email,
        "password_hash": hash_password(password),
        "role": role,
    }
    if _KEY_COLUMN.type.python_type is str:
        values[_KEY] = str(uuid4())
    session.add(User(**values))
    session.flush()
    return True


def issue_token(user: User, session: Session) -> str:
    """Mint a token for `user` and the server-side session row (US-003) it names.

    The row, not the JWT's own `exp`, is what `current_user` and `/auth/logout` act on:
    a token is only ever as good as the session it points to.
    """
    now = datetime.now(UTC)
    jti = str(uuid4())
    session.add(
        SessionModel(
            id=jti,
            user_id=str(getattr(user, _KEY)),
            created_at=now,
            expires_at=now + TOKEN_LIFETIME,
            last_seen_at=now,
        )
    )
    session.commit()
    claims = {
        "sub": str(getattr(user, _KEY)),
        "jti": jti,
        "role": user.role,
        "iat": now,
        "exp": now + TOKEN_LIFETIME,
    }
    return jwt.encode(claims, _SECRET, algorithm=_ALGORITHM)


def revoke_session(session: Session, jti: str) -> None:
    """End the session named `jti` (AC-007): sign-out, one request after, is refused."""
    row = session.get(SessionModel, jti)
    if row is not None and row.revoked_at is None:
        row.revoked_at = datetime.now(UTC)
        session.commit()


def _refused() -> HTTPException:
    return HTTPException(
        status.HTTP_401_UNAUTHORIZED,
        "Sign in first.",
        headers={"WWW-Authenticate": "Bearer"},
    )


def _expired() -> HTTPException:
    return HTTPException(
        SESSION_EXPIRED.status_code,
        SESSION_EXPIRED.message,
        headers={"WWW-Authenticate": "Bearer"},
    )


def _decode_claims(credentials: HTTPAuthorizationCredentials | None) -> dict[str, Any]:
    if credentials is None:
        raise _refused()
    try:
        claims = jwt.decode(credentials.credentials, _SECRET, algorithms=[_ALGORITHM])
        claims["jti"]  # noqa: B018 - presence check, raises KeyError below otherwise
    except (jwt.PyJWTError, KeyError, TypeError, ValueError):
        raise _refused() from None
    return claims


def active_session(claims: dict[str, Any], session: Session) -> SessionModel:
    """The live `SessionModel` row the token's `jti` claim names (US-003).

    Refuses (AC-008) a session that was revoked (sign-out, AC-007), has outlived its
    absolute lifetime, or has sat untouched past `SESSION_INACTIVITY_TIMEOUT`;
    otherwise bumps `last_seen_at`, so the inactivity window restarts from this request.
    """
    row = session.get(SessionModel, claims["jti"])
    if row is None or row.revoked_at is not None:
        raise _expired()
    now = datetime.now(UTC)
    if now >= row.expires_at or now - row.last_seen_at > SESSION_INACTIVITY_TIMEOUT:
        raise _expired()
    row.last_seen_at = now
    session.commit()
    return row


def current_session_id(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    session: Annotated[Session, Depends(get_db)],
) -> str:
    """The signed-in session's id (its token's `jti`). Used by POST /auth/logout."""
    claims = _decode_claims(credentials)
    row = active_session(claims, session)
    return row.id


def current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    session: Annotated[Session, Depends(get_db)],
) -> User:
    """The signed-in user. Add `Depends(current_user)` to any route that needs one."""
    claims = _decode_claims(credentials)
    active_session(claims, session)
    try:
        key = _KEY_COLUMN.type.python_type(claims["sub"])
    except (TypeError, ValueError):
        raise _refused() from None
    user = session.get(User, key)
    if user is None:
        raise _refused()
    return user


@router.post(
    "/login",
    responses={
        WRONG_CREDENTIALS.status_code: {"description": WRONG_CREDENTIALS.message},
    },
)
def login(body: LoginRequest, session: Annotated[Session, Depends(get_db)]) -> LoginResponse:
    """AC-005/AC-006 (US-002): one and the same refusal for a wrong password and for an
    email that is not registered at all (NFR-004), so a failure never tells which of the
    two it was.
    """
    user = find_user(session, body.email.strip())
    if user is None or not verify_password(body.password, user.password_hash or ""):
        raise HTTPException(WRONG_CREDENTIALS.status_code, WRONG_CREDENTIALS.message)
    return LoginResponse(token=issue_token(user, session))


@router.get("/me")
def me(user: Annotated[User, Depends(current_user)]) -> CurrentUser:
    return CurrentUser(id=str(getattr(user, _KEY)), email=user.email, role=user.role)
