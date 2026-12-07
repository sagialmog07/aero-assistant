"""Closing swap requests whose position changed under them. Models only, so that the
services that change the roster can call it without a circular import.

Flushes but does not commit.
"""

from collections.abc import Collection

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import local_time
from app.models import ShiftDemand, SwapRequest
from app.models.swap import EXPIRED, OPEN


def expire_for_slots(session: Session, slot_ids: Collection[int]) -> None:
    """The person asking left the position, or it was emptied: nothing left to replace."""
    if slot_ids:
        session.execute(
            update(SwapRequest)
            .where(SwapRequest.roster_slot_id.in_(slot_ids), SwapRequest.status == OPEN)
            .values(status=EXPIRED, closed_at=local_time.now())
        )


def expire_for_shift(session: Session, shift_id: int) -> None:
    """The shift was cancelled."""
    session.execute(
        update(SwapRequest)
        .where(SwapRequest.shift_demand_id == shift_id, SwapRequest.status == OPEN)
        .values(status=EXPIRED, closed_at=local_time.now())
    )


def expire_started(session: Session) -> int:
    """Open requests on shifts that have started. Run nightly; every read also ignores them."""
    started = select(ShiftDemand.id).where(ShiftDemand.report_at <= local_time.now())
    result = session.execute(
        update(SwapRequest)
        .where(SwapRequest.status == OPEN, SwapRequest.shift_demand_id.in_(started))
        .values(status=EXPIRED, closed_at=local_time.now())
    )
    return int(result.rowcount)  # type: ignore[attr-defined]
