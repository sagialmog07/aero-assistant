"""Login sessions: random tokens that the server checks and can cancel.

Functions flush but do not commit.
"""

import secrets
from hashlib import sha256

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import local_time
from app.models import UserSession


def _hash(token: str) -> str:
    # A fast hash is enough: the token is long and random, so it cannot be guessed the
    # way a password can.
    return sha256(token.encode()).hexdigest()


def create_session(session: Session, account_id: int) -> str:
    """Start a session and return its token, which is not stored anywhere."""
    token = secrets.token_urlsafe(32)
    session.add(
        UserSession(account_id=account_id, token_hash=_hash(token), created_at=local_time.now())
    )
    session.flush()
    return token


def find_session(session: Session, token: str) -> UserSession | None:
    """The session for this token, unless it was cancelled."""
    query = select(UserSession).where(
        UserSession.token_hash == _hash(token), UserSession.revoked_at.is_(None)
    )
    return session.scalars(query).first()


def revoke(session: Session, user_session: UserSession) -> None:
    user_session.revoked_at = local_time.now()
    session.flush()


def revoke_all(session: Session, account_id: int, *, keep_id: int | None = None) -> None:
    """Cancel every session of an account, except `keep_id` if given."""
    statement = update(UserSession).where(
        UserSession.account_id == account_id, UserSession.revoked_at.is_(None)
    )
    if keep_id is not None:
        statement = statement.where(UserSession.id != keep_id)
    session.execute(statement.values(revoked_at=local_time.now()))
