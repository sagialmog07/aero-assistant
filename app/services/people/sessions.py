"""Login sessions: random tokens that the server checks and can cancel.

Functions flush but do not commit.
"""

import secrets
from datetime import timedelta
from hashlib import sha256

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import local_time
from app.models import UserSession
from app.services import agent_access

# "Last used" is this precise. Writing on every request would cost far more than it tells.
LAST_USED_STEP = timedelta(hours=1)
USER_AGENT_LENGTH = 300
# More devices than anyone has; the list shows the most recently used ones.
MAX_LISTED = 100


class UnknownSessionError(Exception):
    """No active session of this account has that id."""


def _hash(token: str) -> str:
    # A fast hash is enough: the token is long and random, so it cannot be guessed the
    # way a password can.
    return sha256(token.encode()).hexdigest()


def create_session(session: Session, account_id: int, user_agent: str | None = None) -> str:
    """Start a session and return its token, which is not stored anywhere."""
    token = secrets.token_urlsafe(32)
    now = local_time.now()
    session.add(
        UserSession(
            account_id=account_id,
            token_hash=_hash(token),
            created_at=now,
            last_used_at=now,
            user_agent=None if user_agent is None else user_agent[:USER_AGENT_LENGTH],
        )
    )
    session.flush()
    return token


def find_session(session: Session, token: str) -> UserSession | None:
    """The session for this token, unless it was cancelled."""
    query = select(UserSession).where(
        UserSession.token_hash == _hash(token), UserSession.revoked_at.is_(None)
    )
    return session.scalars(query).first()


def record_use(session: Session, user_session: UserSession) -> bool:
    """Note that the session was used. Returns whether anything changed."""
    now = local_time.now()
    if now - user_session.last_used_at < LAST_USED_STEP:
        return False
    user_session.last_used_at = now
    session.flush()
    return True


def active_sessions(session: Session, account_id: int) -> list[UserSession]:
    """The account's logged-in devices, most recently used first."""
    query = (
        select(UserSession)
        .where(UserSession.account_id == account_id, UserSession.revoked_at.is_(None))
        .order_by(UserSession.last_used_at.desc(), UserSession.id.desc())
        .limit(MAX_LISTED)
    )
    return list(session.scalars(query))


def revoke_own(session: Session, account_id: int, session_id: int) -> None:
    """Cancel one of the account's own sessions.

    Someone else's session, a cancelled one and a missing one all raise the same error,
    so that nobody can learn which ids exist.
    """
    found = session.get(UserSession, session_id)
    if found is None or found.account_id != account_id or found.revoked_at is not None:
        raise UnknownSessionError
    revoke(session, found)


def revoke(session: Session, user_session: UserSession) -> None:
    user_session.revoked_at = local_time.now()
    session.flush()


def revoke_all(session: Session, account_id: int, *, keep_id: int | None = None) -> None:
    """Cancel every session of an account, except `keep_id` if given, and disconnect
    all its agents: whoever asks for this wants everyone else out.
    """
    agent_access.revoke_all(session, account_id)
    statement = update(UserSession).where(
        UserSession.account_id == account_id, UserSession.revoked_at.is_(None)
    )
    if keep_id is not None:
        statement = statement.where(UserSession.id != keep_id)
    session.execute(statement.values(revoked_at=local_time.now()))
