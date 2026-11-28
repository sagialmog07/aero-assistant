"""Five wrong passwords in a row lock a username for fifteen minutes.

An attempt is counted *before* the password is checked, and cleared if it was right.
Counting afterwards would let many attempts sent at the same moment all be checked
before any of them was counted.
"""

from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import local_time
from app.models import Employee, LoginAttempt
from app.services.permissions import require_manager

MAX_ATTEMPTS = 5
LOCK_TIME = timedelta(minutes=15)


class LoginLockedError(Exception):
    """Too many wrong passwords. Even the right one is refused until the lock ends."""


def count_attempt(session: Session, username: str) -> None:
    """Count an attempt, or refuse it. Commits, so the count survives a failed login."""
    # Lowered by the database, exactly as usernames are compared at login.
    name = func.lower(username.strip())
    session.execute(insert(LoginAttempt).values(username=name).on_conflict_do_nothing())
    # The row lock makes simultaneous attempts take turns.
    row = session.scalars(
        select(LoginAttempt).where(LoginAttempt.username == name).with_for_update()
    ).one()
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


def clear_attempts(session: Session, username: str) -> None:
    """Forget the count, after a right password. Commits."""
    session.execute(
        delete(LoginAttempt).where(LoginAttempt.username == func.lower(username.strip()))
    )
    session.commit()


def unlock(session: Session, manager: Employee, username: str) -> None:
    """A general manager lets a user try again before the lock ends."""
    require_manager(manager)
    clear_attempts(session, username)
