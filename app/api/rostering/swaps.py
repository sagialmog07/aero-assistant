"""Swap requests (D28): ask to be replaced, volunteer, and the manager's approval."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app import local_time
from app.api.deps import DatabaseSession, ManagerLogin, ReadyLogin
from app.api.errors import ApiError
from app.api.inputs import EmptyIsNone
from app.api.rostering.shifts import (
    ASSIGNMENT_REFUSALS,
    PersonOut,
    assignment_refusal,
)
from app.models import SWAP_NOTE_LENGTH, Employee, JobRole, RosterSlot, ShiftDemand, SwapRequest
from app.services.rostering import swaps

router = APIRouter(tags=["swaps"])
managers_router = APIRouter(tags=["managers"])

Note = Annotated[str, Field(max_length=SWAP_NOTE_LENGTH), EmptyIsNone]


class NewSwap(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    shift_id: int
    suggested_employee_id: int | None = None
    note: Note | None = None


class SwapOut(BaseModel):
    id: int
    shift_id: int
    tool_name: str
    tool_color: str
    location: str
    report_at: datetime
    end_at: datetime
    job_role: JobRole
    position: int
    requester: PersonOut
    note: str | None
    created_at: datetime
    mine: bool
    # The requester asked this person in particular.
    suggested_me: bool
    # Qualified, free at that time, and not the requester.
    can_take: bool
    i_volunteered: bool
    volunteer_count: int
    # Only for the requester and the managers: who volunteered.
    volunteers: list[PersonOut]


class SwapApproval(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: int
    confirm_unavailable: bool = False
    confirm_short_break: bool = False
    worker_agreed: bool = False


def _not_found() -> ApiError:
    return ApiError(status.HTTP_404_NOT_FOUND, "not_found")


def _person(employee: Employee) -> PersonOut:
    return PersonOut(
        employee_id=employee.id, first_name=employee.first_name, last_name=employee.last_name
    )


def _out(database: Session, request: SwapRequest, me: Employee) -> SwapOut:
    shift = database.get_one(ShiftDemand, request.shift_demand_id)
    slot = database.get_one(RosterSlot, request.roster_slot_id)
    requester = database.get_one(Employee, request.requester_id)
    volunteers = swaps.volunteers_of(database, request)
    is_manager = me.permission_role.value == "manager"
    mine = request.requester_id == me.id
    return SwapOut(
        id=request.id,
        shift_id=shift.id,
        tool_name=shift.tool.name,
        tool_color=shift.tool.color,
        location=shift.location,
        report_at=shift.report_at.astimezone(local_time.LOCAL_ZONE),
        end_at=shift.end_at.astimezone(local_time.LOCAL_ZONE),
        job_role=slot.job_role,
        position=slot.position,
        requester=_person(requester),
        note=request.note,
        created_at=request.created_at.astimezone(local_time.LOCAL_ZONE),
        mine=mine,
        suggested_me=request.suggested_id == me.id,
        can_take=swaps.can_take(database, me, request),
        i_volunteered=any(v.id == me.id for v in volunteers),
        volunteer_count=len(volunteers),
        volunteers=[_person(v) for v in volunteers] if mine or is_manager else [],
    )


_REFUSALS: dict[type[Exception], tuple[int, str]] = {
    swaps.NotYourShiftError: (status.HTTP_404_NOT_FOUND, "not_found"),
    swaps.NotPublishedError: (status.HTTP_409_CONFLICT, "swap_not_published"),
    swaps.ShiftOverError: (status.HTTP_409_CONFLICT, "swap_shift_over"),
    swaps.AlreadyOpenError: (status.HTTP_409_CONFLICT, "swap_already_open"),
    swaps.SwapClosedError: (status.HTTP_409_CONFLICT, "swap_closed"),
    swaps.CannotTakeError: (status.HTTP_409_CONFLICT, "swap_cannot_take"),
    swaps.NotAVolunteerError: (status.HTTP_409_CONFLICT, "swap_not_a_volunteer"),
    swaps.SharedLeadError: (status.HTTP_409_CONFLICT, "remove_shared_lead_first"),
}
# An id that does not exist, or is somebody else's, is "not found".
_CAUGHT: tuple[type[Exception], ...] = (*_REFUSALS, LookupError)


def _refusal(error: Exception) -> ApiError:
    status_code, code = _REFUSALS.get(type(error), (status.HTTP_404_NOT_FOUND, "not_found"))
    return ApiError(status_code, code)


@router.get("/swaps")
def list_swaps(login: ReadyLogin, database: DatabaseSession) -> list[SwapOut]:
    """Open requests on shifts that have not started. A manager sees all of them; anyone
    else sees their own and the ones they could take.
    """
    me = login.employee
    is_manager = me.permission_role.value == "manager"
    result = []
    for request in swaps.open_requests(database):
        out = _out(database, request, me)
        if is_manager or out.mine or out.can_take:
            result.append(out)
    return result


@router.post("/swaps", status_code=status.HTTP_201_CREATED)
def ask_for_swap(body: NewSwap, login: ReadyLogin, database: DatabaseSession) -> SwapOut:
    """Ask to be replaced on your own position of a published shift."""
    try:
        request = swaps.ask(
            database,
            login.employee,
            body.shift_id,
            swaps.Details(suggested_id=body.suggested_employee_id, note=body.note),
        )
    except _CAUGHT as error:
        raise _refusal(error) from None
    result = _out(database, request, login.employee)
    database.commit()
    return result


@router.delete("/swaps/{request_id}", status_code=status.HTTP_204_NO_CONTENT)
def withdraw_swap(request_id: int, login: ReadyLogin, database: DatabaseSession) -> Response:
    """The requester takes the request back."""
    try:
        swaps.withdraw(database, login.employee, request_id)
    except _CAUGHT as error:
        raise _refusal(error) from None
    database.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/swaps/{request_id}/volunteer", status_code=status.HTTP_204_NO_CONTENT)
def volunteer_for_swap(request_id: int, login: ReadyLogin, database: DatabaseSession) -> Response:
    try:
        swaps.volunteer(database, login.employee, request_id)
    except _CAUGHT as error:
        raise _refusal(error) from None
    database.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/swaps/{request_id}/volunteer", status_code=status.HTTP_204_NO_CONTENT)
def step_back_from_swap(request_id: int, login: ReadyLogin, database: DatabaseSession) -> Response:
    try:
        swaps.step_back(database, login.employee, request_id)
    except _CAUGHT as error:
        raise _refusal(error) from None
    database.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@managers_router.post("/swaps/{request_id}/approve", status_code=status.HTTP_204_NO_CONTENT)
def approve_swap(
    request_id: int, body: SwapApproval, login: ManagerLogin, database: DatabaseSession
) -> Response:
    """Take the requester off the position and put the chosen volunteer on it, with the
    same checks and confirmations as a manual assignment.
    """
    try:
        swaps.approve(
            database,
            login.employee,
            request_id,
            body.employee_id,
            confirm_unavailable=body.confirm_unavailable,
            confirm_short_break=body.confirm_short_break,
            worker_agreed=body.worker_agreed,
        )
    except ASSIGNMENT_REFUSALS as error:
        raise assignment_refusal(error) from None
    except _CAUGHT as error:
        raise _refusal(error) from None
    database.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
