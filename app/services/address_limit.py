"""Limits on logging in and signing up from one network address.

The limit on one username (`login_limit.py`) does not stop someone who tries many different
usernames. The limits here are generous, because a whole office shares one address.

Both functions commit, so a count survives a request that fails.
"""

from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import case, delete, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import local_time
from app.models import AddressAttempt


class AddressLimitError(Exception):
    """Too many attempts from this address. Try again after the window ends."""


@dataclass(frozen=True)
class Limit:
    action: str
    attempts: int
    window: timedelta


# Only wrong attempts stay counted for logging in: a right password gives its attempt back.
LOGIN = Limit("login", 30, timedelta(minutes=15))
SIGNUP = Limit("signup", 30, timedelta(hours=1))


def count(session: Session, limit: Limit, address: str) -> None:
    """Count an attempt, or refuse it."""
    now = local_time.now()
    # Addresses are personal data: finished windows are removed as soon as anyone tries.
    session.execute(
        delete(AddressAttempt).where(
            AddressAttempt.action == limit.action,
            AddressAttempt.window_started_at <= now - limit.window,
        )
    )
    # One statement, so attempts sent at the same moment cannot slip past the limit.
    row = insert(AddressAttempt).values(
        action=limit.action, address=address, attempts=1, window_started_at=now
    )
    attempts = session.scalar(
        row.on_conflict_do_update(
            index_elements=[AddressAttempt.action, AddressAttempt.address],
            # Stops growing one past the limit, so hammering cannot overflow the number.
            set_={
                "attempts": case(
                    (AddressAttempt.attempts > limit.attempts, AddressAttempt.attempts),
                    else_=AddressAttempt.attempts + 1,
                )
            },
        ).returning(AddressAttempt.attempts)
    )
    session.commit()
    assert attempts is not None
    if attempts > limit.attempts:
        raise AddressLimitError


def give_back(session: Session, limit: Limit, address: str) -> None:
    """The attempt turned out to be honest."""
    session.execute(
        update(AddressAttempt)
        .where(
            AddressAttempt.action == limit.action,
            AddressAttempt.address == address,
            AddressAttempt.attempts > 0,
        )
        .values(attempts=AddressAttempt.attempts - 1)
    )
    session.commit()
