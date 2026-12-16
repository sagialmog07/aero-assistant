"""Roster publication: marking a week's roster as visible to employees.

Every press of "publish" also keeps a version: a copy of the week as it was shown, with the
latest scheduler run (and so its seed).
"""

from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import Date, cast, exists, func, select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import local_time
from app.models import (
    Assignment,
    Employee,
    RosterPublication,
    RosterPublicationVersion,
    ScheduleRun,
    ShiftDemand,
)
from app.services import audit
from app.services.messaging.notifications import notify
from app.services.people.permissions import require_manager
from app.services.planning import shortfalls
from app.services.planning.weeks import require_week_start
from app.services.rostering.shifts import week_shifts_public


def publish_week(session: Session, manager: Employee, week_start: date) -> RosterPublication:
    """Mark a week's roster as published and keep this version of it. Returns the record.

    Refused (`ShortfallsNotApprovedError`) while someone below their contract is unticked.
    """
    require_manager(manager)
    shortfalls.require_all_approved(session, week_start)
    now = local_time.now()
    row = insert(RosterPublication).values(
        week_start=week_start, published_at=now, published_by_id=manager.id, version=1
    )
    # One statement that also locks the week's row, so two presses at the same moment take
    # turns and get different version numbers.
    session.execute(
        row.on_conflict_do_update(
            index_elements=[RosterPublication.week_start],
            set_={
                "published_at": now,
                "published_by_id": manager.id,
                "version": RosterPublication.version + 1,
            },
        )
    )
    publication = session.scalars(
        select(RosterPublication)
        .where(RosterPublication.week_start == week_start)
        .execution_options(populate_existing=True)
    ).one()
    latest = session.scalar(
        select(func.max(RosterPublicationVersion.number)).where(
            RosterPublicationVersion.week_start == week_start
        )
    )
    number = (latest or 0) + 1
    run_id = session.scalar(
        select(func.max(ScheduleRun.id)).where(ScheduleRun.week_start == week_start)
    )
    session.add(
        RosterPublicationVersion(
            week_start=week_start,
            number=number,
            published_at=now,
            published_by_id=manager.id,
            schedule_run_id=run_id,
            roster=week_copy(session, week_start),
        )
    )
    if publication.version == 1:
        # The week's first publication tells everyone that the roster is out. Later
        # versions tell only the people a change concerns (`roster_notices`). The upsert
        # above takes turns on the week's row, so only one of two presses at once is first.
        notify(
            session,
            everyone_but(session, manager.id),
            "week_published",
            {"week_start": week_start.isoformat()},
        )
    audit.record(
        session,
        audit.Action.ROSTER_PUBLISHED,
        manager,
        audit.Subject.ROSTER,
        subject_name=week_start.isoformat(),
        after={"number": number},
    )
    session.flush()
    return publication


def everyone_but(session: Session, employee_id: int) -> list[int]:
    """Everyone who has not left, apart from one person."""
    return list(
        session.scalars(
            select(Employee.id).where(Employee.deactivated_at.is_(None), Employee.id != employee_id)
        )
    )


def plan_copy(session: Session, manager: Employee, week_start: date) -> list[dict[str, Any]]:
    """`week_copy` for a general manager, who may see a week before it is published."""
    require_manager(manager)
    require_week_start(week_start)
    return week_copy(session, week_start)


def week_copy(session: Session, week_start: date) -> list[dict[str, Any]]:
    """The week as a publish would record it now: its shifts, who is on each position and
    which positions are empty. People are kept by id: they are deactivated and never deleted.
    """
    shifts: list[ShiftDemand] = week_shifts_public(session, week_start)
    query = select(Assignment).where(Assignment.shift_demand_id.in_([s.id for s in shifts]))
    on_shift: defaultdict[int, dict[int, int]] = defaultdict(dict)
    with_lodging: set[int] = set()
    for assignment in session.scalars(query):
        on_shift[assignment.shift_demand_id][assignment.roster_slot_id] = assignment.employee_id
        if assignment.lodging:
            with_lodging.add(assignment.roster_slot_id)
    return [
        {
            "shift_id": shift.id,
            "tool": shift.tool.name,
            "location": shift.location,
            "report_at": shift.report_at.astimezone(local_time.LOCAL_ZONE).isoformat(),
            "end_at": shift.end_at.astimezone(local_time.LOCAL_ZONE).isoformat(),
            "cancelled": shift.cancelled_at is not None,
            "positions": [
                {
                    "job_role": slot.job_role,
                    "position": slot.position,
                    "employee_id": on_shift[shift.id].get(slot.id),
                    "lodging": slot.id in with_lodging,
                }
                for slot in shift.slots
            ],
        }
        for shift in shifts
    ]


def published_weeks(
    session: Session, *, limit: int, before: date | None
) -> list[RosterPublication]:
    """The published weeks, newest first. Anyone may know which weeks were published."""
    query = select(RosterPublication).order_by(RosterPublication.week_start.desc()).limit(limit)
    if before is not None:
        query = query.where(RosterPublication.week_start < before)
    return list(session.scalars(query))


# How far back records are kept (spec: two years).
HISTORY = timedelta(days=2 * 365)


_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def cursor_of(assignment: Assignment) -> str:
    """Where a page of `own_assignments` ended: "<start in microseconds since 1970>.<id>"."""
    micros = (assignment.start_at - _EPOCH) // timedelta(microseconds=1)
    return f"{micros}.{assignment.id}"


def place_of(cursor: str) -> tuple[datetime, int]:
    """The `before` of `own_assignments` for a cursor. `ValueError` if it is not one."""
    micros, _, assignment_id = cursor.partition(".")
    try:
        return _EPOCH + timedelta(microseconds=int(micros)), int(assignment_id)
    except OverflowError:
        raise ValueError(cursor) from None


def own_assignments(
    session: Session, employee: Employee, *, limit: int, before: tuple[datetime, int] | None
) -> list[tuple[Assignment, ShiftDemand]]:
    """The person's own shifts in published weeks, newest first, up to two years back.

    A shift is shown when a week it touches was published, exactly like the published
    roster, so this never reveals more than that screen does.
    """
    first_day = cast(func.timezone(local_time.LOCAL_ZONE.key, ShiftDemand.report_at), Date)
    # A moment before the end, so a shift ending exactly at midnight does not touch the next day.
    last_moment = ShiftDemand.end_at - timedelta(microseconds=1)
    last_day = cast(func.timezone(local_time.LOCAL_ZONE.key, last_moment), Date)
    in_a_published_week = exists().where(
        RosterPublication.week_start <= last_day,
        RosterPublication.week_start + 6 >= first_day,
    )
    query = (
        select(Assignment, ShiftDemand)
        .join(ShiftDemand, ShiftDemand.id == Assignment.shift_demand_id)
        .where(
            Assignment.employee_id == employee.id,
            ShiftDemand.report_at >= local_time.now() - HISTORY,
            ShiftDemand.draft_at.is_(None),
            in_a_published_week,
        )
        .order_by(Assignment.start_at.desc(), Assignment.id.desc())
        .limit(limit)
    )
    if before is not None:
        query = query.where(tuple_(Assignment.start_at, Assignment.id) < before)
    return [(assignment, shift) for assignment, shift in session.execute(query)]


def get_publication(session: Session, week_start: date) -> RosterPublication | None:
    """Return the publication record for a week, or None if not yet published."""
    return session.scalar(
        select(RosterPublication).where(RosterPublication.week_start == week_start)
    )


def versions(
    session: Session, manager: Employee, week_start: date, *, limit: int, before: int | None
) -> list[tuple[RosterPublicationVersion, Employee, int | None]]:
    """Newest first, each with who published it and the seed of its scheduler run."""
    require_manager(manager)
    query = (
        select(RosterPublicationVersion, Employee, ScheduleRun.seed)
        .join(Employee, Employee.id == RosterPublicationVersion.published_by_id)
        .outerjoin(ScheduleRun, ScheduleRun.id == RosterPublicationVersion.schedule_run_id)
        .where(RosterPublicationVersion.week_start == week_start)
        .order_by(RosterPublicationVersion.number.desc())
        .limit(limit)
    )
    if before is not None:
        query = query.where(RosterPublicationVersion.number < before)
    return [(version, person, seed) for version, person, seed in session.execute(query)]


def version(
    session: Session, manager: Employee, week_start: date, number: int
) -> RosterPublicationVersion | None:
    require_manager(manager)
    return session.scalar(
        select(RosterPublicationVersion).where(
            RosterPublicationVersion.week_start == week_start,
            RosterPublicationVersion.number == number,
        )
    )


def names_in(session: Session, roster: list[dict[str, Any]]) -> dict[int, str]:
    """The names of the people in a stored version."""
    ids = {
        position["employee_id"]
        for shift in roster
        for position in shift["positions"]
        if position["employee_id"] is not None
    }
    people = session.scalars(select(Employee).where(Employee.id.in_(ids)))
    return {person.id: f"{person.first_name} {person.last_name}" for person in people}
