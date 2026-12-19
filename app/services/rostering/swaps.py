"""Swap requests (D28): a worker asks to be replaced, qualified people volunteer, and a
general manager picks one.

- Only the person on a position may ask, and only on a published shift that has not started
  and is not cancelled. One open request per position.
- Told: everyone qualified for that position (job role, tool, lead flag for a lead), whatever
  their constraints, because they may be able to come anyway. Not told: the requester, people
  already on the shift, the deactivated and the general managers. The person the requester
  suggested gets a message of their own.
- A volunteer is checked here, not on the screen: qualified, not on the shift, no overlap.
- Approval is one transaction: the requester leaves the position and the volunteer is
  assigned with the same checks as a manual assignment. Two managers approving at once: the
  second finds the request closed.

Functions flush but do not commit.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import local_time
from app.models import (
    LEAD_POSITION,
    Assignment,
    Employee,
    RosterPublication,
    RosterSlot,
    ShiftDemand,
    SwapRequest,
    SwapVolunteer,
)
from app.models.swap import APPROVED, OPEN, WITHDRAWN
from app.scheduler.rules import qualifies
from app.services import audit
from app.services.messaging.notifications import manager_ids, notify
from app.services.messaging.roster_notices import shift_values
from app.services.people.permissions import require_manager
from app.services.planning.scheduling import may_be_suggested, schedulable_people
from app.services.rostering import assignments

# More open requests than this cannot be on upcoming shifts at once; the cap bounds the list.
MAX_LISTED = 200


class NotYourShiftError(Exception):
    """The person is not on that shift."""


class NotPublishedError(Exception):
    """Nobody has seen this roster yet, so there is nothing to swap."""


class ShiftOverError(Exception):
    """The shift has started, ended or was cancelled."""


class AlreadyOpenError(Exception):
    """This position already has an open request."""


class SwapClosedError(Exception):
    """The request is no longer open."""


class CannotTakeError(Exception):
    """Not qualified for the position, or already busy at that time."""


class SharedLeadError(Exception):
    """The requester also leads the other shift of a mission from this same assignment."""


class NotAVolunteerError(Exception):
    """The person the manager chose did not volunteer."""


@dataclass(frozen=True)
class Details:
    suggested_id: int | None = None
    note: str | None = None


def _slot_of(session: Session, request: SwapRequest) -> RosterSlot:
    return session.get_one(RosterSlot, request.roster_slot_id)


def can_take(session: Session, employee: Employee, request: SwapRequest) -> bool:
    """Qualified for the position, free at that time, and not already on the shift."""
    shift = session.get_one(ShiftDemand, request.shift_demand_id)
    slot = _slot_of(session, request)
    if employee.id == request.requester_id or employee.deactivated_at is not None:
        return False
    if not qualifies(
        employee, slot.job_role.value, shift.tool_id, lead=slot.position == LEAD_POSITION
    ):
        return False
    busy = select(Assignment.id).where(
        Assignment.employee_id == employee.id,
        Assignment.start_at < shift.end_at,
        Assignment.end_at > shift.report_at,
    )
    return session.scalar(busy.limit(1)) is None


def people_to_tell(session: Session, request: SwapRequest) -> list[int]:
    shift = session.get_one(ShiftDemand, request.shift_demand_id)
    slot = _slot_of(session, request)
    on_shift = set(
        session.scalars(
            select(Assignment.employee_id).where(Assignment.shift_demand_id == shift.id)
        )
    )
    return [
        employee.id
        for employee in schedulable_people(session, lock=False)
        if employee.id not in on_shift
        and may_be_suggested(employee)
        and qualifies(
            employee, slot.job_role.value, shift.tool_id, lead=slot.position == LEAD_POSITION
        )
    ]


def is_published(session: Session, shift: ShiftDemand) -> bool:
    if shift.draft_at is not None:
        return False
    weeks = local_time.weeks_touched(shift.report_at, shift.end_at)
    found = session.scalar(
        select(RosterPublication.week_start).where(RosterPublication.week_start.in_(weeks)).limit(1)
    )
    return found is not None


def open_requests(session: Session) -> list[SwapRequest]:
    """Open requests on shifts that have not started, soonest first."""
    query = (
        select(SwapRequest)
        .join(ShiftDemand, ShiftDemand.id == SwapRequest.shift_demand_id)
        .where(
            SwapRequest.status == OPEN,
            ShiftDemand.report_at > local_time.now(),
            ShiftDemand.cancelled_at.is_(None),
        )
        .order_by(ShiftDemand.report_at, SwapRequest.id)
        .limit(MAX_LISTED)
    )
    return list(session.scalars(query))


def open_slot_ids(session: Session, shift_ids: Sequence[int]) -> set[int]:
    """Positions with an open request, for the badge on the roster."""
    if not shift_ids:
        return set()
    query = (
        select(SwapRequest.roster_slot_id)
        .join(ShiftDemand, ShiftDemand.id == SwapRequest.shift_demand_id)
        .where(
            SwapRequest.shift_demand_id.in_(shift_ids),
            SwapRequest.status == OPEN,
            ShiftDemand.report_at > local_time.now(),
        )
    )
    return set(session.scalars(query))


def volunteers_of(session: Session, request: SwapRequest) -> list[Employee]:
    query = (
        select(Employee)
        .join(SwapVolunteer, SwapVolunteer.employee_id == Employee.id)
        .where(SwapVolunteer.request_id == request.id)
        .order_by(SwapVolunteer.id)
    )
    return list(session.scalars(query))


def _open_request(session: Session, request_id: int, *, lock: bool = False) -> SwapRequest:
    query = select(SwapRequest).where(SwapRequest.id == request_id)
    if lock:
        query = query.with_for_update()
    request = session.scalar(query.execution_options(populate_existing=lock))
    if request is None:
        raise LookupError
    shift = session.get_one(ShiftDemand, request.shift_demand_id)
    if (
        request.status != OPEN
        or shift.cancelled_at is not None
        or shift.report_at <= local_time.now()
    ):
        raise SwapClosedError
    return request


def find_request(session: Session, request_id: int) -> SwapRequest:
    """Raises `LookupError` for an id that does not exist."""
    request = session.get(SwapRequest, request_id)
    if request is None:
        raise LookupError
    return request


def ask(session: Session, employee: Employee, shift_id: int, details: Details) -> SwapRequest:
    shift = session.get(ShiftDemand, shift_id)
    # Read under a lock, so that a cancellation at this moment finishes first.
    if shift is not None:
        session.refresh(shift, with_for_update={"read": True})
    mine = (
        None
        if shift is None
        else session.scalar(
            select(Assignment).where(
                Assignment.shift_demand_id == shift.id, Assignment.employee_id == employee.id
            )
        )
    )
    if shift is None or mine is None:
        raise NotYourShiftError
    if shift.cancelled_at is not None or shift.report_at <= local_time.now():
        raise ShiftOverError
    if not is_published(session, shift):
        raise NotPublishedError
    slot = session.get_one(RosterSlot, mine.roster_slot_id)
    if details.suggested_id is not None:
        suggested = session.get(Employee, details.suggested_id)
        on_shift = session.scalar(
            select(Assignment.id).where(
                Assignment.shift_demand_id == shift.id,
                Assignment.employee_id == details.suggested_id,
            )
        )
        if (
            suggested is None
            or suggested.id == employee.id
            or on_shift is not None
            or not may_be_suggested(suggested)
            or suggested.deactivated_at is not None
            or not qualifies(
                suggested, slot.job_role.value, shift.tool_id, lead=slot.position == LEAD_POSITION
            )
        ):
            raise CannotTakeError
    request = SwapRequest(
        shift_demand_id=shift.id,
        roster_slot_id=slot.id,
        requester_id=employee.id,
        suggested_id=details.suggested_id,
        note=details.note,
        status=OPEN,
        created_at=local_time.now(),
    )
    try:
        with session.begin_nested():
            session.add(request)
    except IntegrityError as error:
        if "uq_swap_request_one_open" in str(error.orig):
            raise AlreadyOpenError from error
        raise
    told = people_to_tell(session, request)
    values = {**shift_values(shift), "tool_name": shift.tool.name, "request_id": request.id}
    notify(
        session,
        [person for person in told if person != request.suggested_id],
        "swap_requested",
        values,
    )
    if request.suggested_id is not None:
        notify(session, [request.suggested_id], "swap_suggested", values)
    return request


def withdraw(session: Session, employee: Employee, request_id: int) -> SwapRequest:
    """The requester takes the request back."""
    request = find_request(session, request_id)
    if request.requester_id != employee.id:
        raise LookupError  # not theirs: as if it did not exist
    request = _open_request(session, request_id, lock=True)
    request.status = WITHDRAWN
    request.closed_at = local_time.now()
    session.flush()
    return request


def volunteer(session: Session, employee: Employee, request_id: int) -> SwapVolunteer:
    request = _open_request(session, request_id)
    # Read again under a lock, as `check_person` does: a deactivation at this moment
    # finishes first.
    session.refresh(employee, with_for_update={"key_share": True})
    if not can_take(session, employee, request):
        raise CannotTakeError
    found = session.scalar(
        select(SwapVolunteer).where(
            SwapVolunteer.request_id == request.id, SwapVolunteer.employee_id == employee.id
        )
    )
    if found is not None:
        return found
    found = SwapVolunteer(
        request_id=request.id, employee_id=employee.id, created_at=local_time.now()
    )
    session.add(found)
    session.flush()
    shift = session.get_one(ShiftDemand, request.shift_demand_id)
    notify(
        session,
        [request.requester_id, *manager_ids(session)],
        "swap_volunteer",
        {**shift_values(shift), "request_id": request.id},
    )
    return found


def step_back(session: Session, employee: Employee, request_id: int) -> None:
    """A volunteer changes their mind."""
    request = _open_request(session, request_id)
    found = session.scalar(
        select(SwapVolunteer).where(
            SwapVolunteer.request_id == request.id, SwapVolunteer.employee_id == employee.id
        )
    )
    if found is not None:
        session.delete(found)
        session.flush()


def approve(
    session: Session,
    manager: Employee,
    request_id: int,
    replacement_id: int,
    *,
    confirm_unavailable: bool = False,
    confirm_short_break: bool = False,
    worker_agreed: bool = False,
) -> SwapRequest:
    """Swap the two people. Raises what `assignments.assign` raises, with nothing changed."""
    require_manager(manager)
    # Held until the transaction ends: a second approval waits, then finds it closed.
    request = _open_request(session, request_id, lock=True)
    chosen = session.scalar(
        select(Employee)
        .join(SwapVolunteer, SwapVolunteer.employee_id == Employee.id)
        .where(SwapVolunteer.request_id == request.id, Employee.id == replacement_id)
    )
    if chosen is None:
        raise NotAVolunteerError
    shift = session.get_one(ShiftDemand, request.shift_demand_id)
    slot = _slot_of(session, request)
    current = session.scalar(
        select(Assignment).where(
            Assignment.roster_slot_id == slot.id, Assignment.employee_id == request.requester_id
        )
    )
    if current is None:  # the requester was taken off by hand in the meantime
        request.status = "expired"
        request.closed_at = local_time.now()
        session.flush()
        raise SwapClosedError
    # Taking a lead off also takes their shared copy off the mission's other shift, and the
    # replacement would get only this one. The manager removes the copy first, knowingly.
    if session.scalar(select(Assignment.id).where(Assignment.shared_with_id == current.id)):
        raise SharedLeadError
    others = [v.id for v in volunteers_of(session, request) if v.id != chosen.id]
    # A nested transaction: if the replacement is refused, the requester stays.
    with session.begin_nested():
        # Closed first, so that taking the requester off does not mark it as expired.
        request.status = APPROVED
        request.closed_at = local_time.now()
        request.replacement_id = chosen.id
        request.approved_by_id = manager.id
        session.flush()
        assignments.unassign(session, manager, current)
        assignments.assign(
            session,
            manager,
            slot,
            chosen,
            confirm_unavailable=confirm_unavailable,
            confirm_short_break=confirm_short_break,
            worker_agreed=worker_agreed,
        )
    audit.record(
        session,
        audit.Action.SWAP_APPROVED,
        manager,
        audit.Subject.SHIFT,
        subject_id=shift.id,
        after={"requester_id": request.requester_id, "replacement_id": chosen.id},
    )
    values = {**shift_values(shift), "tool_name": shift.tool.name, "request_id": request.id}
    notify(session, [request.requester_id], "swap_approved", {**values, "as": "requester"})
    notify(session, [chosen.id], "swap_approved", {**values, "as": "replacement"})
    notify(session, others, "swap_declined", values)
    return request
