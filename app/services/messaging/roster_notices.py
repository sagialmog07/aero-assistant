"""Telling people about changes to their shifts."""

from collections.abc import Iterable, Sequence

from sqlalchemy import delete, select, tuple_
from sqlalchemy.orm import Session

from app import local_time
from app.models import Assignment, Notification, RosterPublication, ShiftDemand
from app.services.messaging.notifications import notify


def shift_values(shift: ShiftDemand) -> dict[str, object]:
    return {
        "shift_id": shift.id,
        "location": shift.location,
        "report_at": shift.report_at.astimezone(local_time.LOCAL_ZONE).isoformat(),
        "end_at": shift.end_at.astimezone(local_time.LOCAL_ZONE).isoformat(),
    }


def people_on(session: Session, shift_id: int) -> list[int]:
    query = select(Assignment.employee_id).where(Assignment.shift_demand_id == shift_id)
    return list(session.scalars(query))


def roster_changed(session: Session, shift: ShiftDemand, also: Iterable[int] = ()) -> None:
    """`rosters_changed` for one shift. `also` are people taken off it."""
    rosters_changed(session, [shift], also)


def rosters_changed(
    session: Session, shifts: Sequence[ShiftDemand], also: Iterable[int] = ()
) -> None:
    """After publication, a change to who is on a shift is told to everyone on it, and to
    whoever was taken off (`also`). Before publication nobody has seen the roster.

    Several changes to one shift leave each person one unread message about it. The number
    of queries does not grow with the number of shifts.
    """
    # A draft is invisible to workers until a manager adds it to the plan: nothing is told.
    coming = [
        shift for shift in shifts if shift.end_at > local_time.now() and shift.draft_at is None
    ]
    if not coming:
        return
    weeks_of = {s.id: local_time.weeks_touched(s.report_at, s.end_at) for s in coming}
    published = set(
        session.scalars(
            select(RosterPublication.week_start).where(
                RosterPublication.week_start.in_({w for weeks in weeks_of.values() for w in weeks})
            )
        )
    )
    seen = [shift for shift in coming if published.intersection(weeks_of[shift.id])]
    if not seen:
        return
    removed = set(also)
    told = {shift.id: set(removed) for shift in seen}
    query = select(Assignment.shift_demand_id, Assignment.employee_id).where(
        Assignment.shift_demand_id.in_(told)
    )
    for shift_id, employee_id in session.execute(query):
        told[shift_id].add(employee_id)
    pairs = [(person, shift_id) for shift_id, people in told.items() for person in people]
    if not pairs:
        return
    session.execute(
        delete(Notification).where(
            Notification.kind == "roster_changed",
            Notification.read_at.is_(None),
            tuple_(Notification.employee_id, Notification.params["shift_id"].as_integer()).in_(
                pairs
            ),
        )
    )
    for shift in seen:
        notify(session, told[shift.id], "roster_changed", shift_values(shift))
