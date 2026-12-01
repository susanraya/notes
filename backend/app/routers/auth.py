"""POST /auth/logout: end the caller's session (AC-007, US-003).

The request carries no body (the session to end is the one the bearer token names) and
the response carries nothing back either, so a successful sign-out is a bare 204. A
request made with that same token afterwards is refused exactly as an expired one is
(AC-008), since revoking it (`revoke_session`) is what makes it one.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.auth import current_session_id, revoke_session
from app.database import get_db
from app.errors import SESSION_EXPIRED

router = APIRouter(prefix="/auth", tags=["Auth"])


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        SESSION_EXPIRED.status_code: {"description": SESSION_EXPIRED.message},
    },
)
def logout(
    session_id: Annotated[str, Depends(current_session_id)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    """Revoke the current session token (AC-007)."""
    revoke_session(db, session_id)
    return None
