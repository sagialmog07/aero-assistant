"""At most 50 sign-ups a day; a general manager can open 10 more at a time.

Functions flush but do not commit.
"""

from dataclasses import dataclass

from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import local_time
from app.models import Employee, SignupDay
from app.services import audit
from app.services.people.permissions import require_manager

DAILY_LIMIT = 50
EXTRA_STEP = 10


class SignupLimitError(Exception):
    """Today's places are used up."""


@dataclass(frozen=True)
class SignupPlaces:
    used: int
    limit: int


def take_place(session: Session) -> None:
    """Use one of today's places. It is given back if the transaction is rolled back."""
    today = local_time.today()
    session.execute(insert(SignupDay).values(day=today).on_conflict_do_nothing())
    # Checking and counting in one statement: two sign-ups cannot both take the last
    # place, because the second waits for the first and then sees the new count.
    taken = session.execute(
        update(SignupDay)
        .where(SignupDay.day == today, SignupDay.used < DAILY_LIMIT + SignupDay.extra)
        .values(used=SignupDay.used + 1)
        .returning(SignupDay.used)
    ).first()
    if taken is None:
        raise SignupLimitError


def open_more_places(session: Session, manager: Employee) -> SignupPlaces:
    """Add 10 places for today only. May be repeated."""
    require_manager(manager)
    statement = insert(SignupDay).values(day=local_time.today(), extra=EXTRA_STEP)
    used, extra = session.execute(
        statement.on_conflict_do_update(
            index_elements=[SignupDay.day], set_={"extra": SignupDay.extra + EXTRA_STEP}
        ).returning(SignupDay.used, SignupDay.extra)
    ).one()
    limit = DAILY_LIMIT + extra
    audit.record(
        session,
        audit.Action.SIGNUP_PLACES_OPENED,
        manager,
        audit.Subject.SIGNUP_DAY,
        subject_name=local_time.today().isoformat(),
        before={"limit": limit - EXTRA_STEP},
        after={"limit": limit},
    )
    return SignupPlaces(used=used, limit=limit)
