"""Five wrong passwords in a row lock a username for fifteen minutes.

An attempt is counted *before* the password is checked, and cleared if it was right.
Counting afterwards would let many attempts sent at the same moment all be checked
before any of them was counted.
"""

from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from app import local_time
from app.models import Employee, LoginAttempt
from app.services import audit
from app.services.people.permissions import require_manager

MAX_ATTEMPTS = 5
LOCK_TIME = timedelta(minutes=15)


class LoginLockedError(Exception):
    """Too many wrong passwords. Even the right one is refused until the lock ends."""


def count_attempt(session: Session, username: str) -> None:
    """Count an attempt, or refuse it. Commits, so the count survives a failed login."""
    # Lowered by the database, exactly as usernames are compared at login.
    name = func.lower(username.strip())
    row = _locked_row(session, name)
    now = local_time.now()
    if row.locked_until is not None:
        if now < row.locked_until:
            session.rollback()
            raise LoginLockedError
        row.failed_attempts, row.locked_until = 0, None  # the lock ended: start again
    row.failed_attempts += 1
    if row.failed_attempts >= MAX_ATTEMPTS:
        # If this last attempt is right, clearing it removes the lock.
        row.locked_until = now + LOCK_TIME
    session.commit()


def _locked_row(session: Session, name: ColumnElement[str]) -> LoginAttempt:
    """The username's row, locked until we commit. Created first if there is none.

    One statement does both: a conflicting insert updates the row (to itself), which locks
    it and returns it, so simultaneous attempts take turns. Inserting and then reading in two
    steps lost the row when a right password deleted it in between.
    """
    upsert = (
        insert(LoginAttempt)
        .values(username=name)
        .on_conflict_do_update(index_elements=[LoginAttempt.username], set_={"username": name})
        .returning(LoginAttempt)
    )
    return session.scalars(upsert, execution_options={"populate_existing": True}).one()


def clear_attempts(session: Session, username: str) -> None:
    """Forget the count, after a right password. Commits."""
    forget_attempts(session, username)
    session.commit()


def forget_attempts(session: Session, username: str) -> None:
    """The same, without committing, for callers with more to save."""
    session.execute(
        delete(LoginAttempt).where(LoginAttempt.username == func.lower(username.strip()))
    )


def unlock(session: Session, manager: Employee, username: str) -> None:
    """A general manager lets a user try again before the lock ends. Commits."""
    require_manager(manager)
    row = session.scalars(
        select(LoginAttempt)
        .where(LoginAttempt.username == func.lower(username.strip()))
        .with_for_update()
    ).one_or_none()
    if row is None:
        return  # nothing to unlock, so nothing to record
    locked_until = None if row.locked_until is None else row.locked_until.isoformat()
    audit.record(
        session,
        audit.Action.LOGIN_UNLOCKED,
        manager,
        audit.Subject.LOGIN,
        subject_name=row.username,
        before={"failed_attempts": row.failed_attempts, "locked_until": locked_until},
        after={"failed_attempts": 0, "locked_until": None},
    )
    clear_attempts(session, username)
