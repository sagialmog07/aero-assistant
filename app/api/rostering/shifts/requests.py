"""Client shifts: creating them, the week's list with its "חסר" positions, changing,
cancelling and deleting them. General managers only: employees see shifts only in a
published roster.
"""

from typing import Annotated

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError

from app.api.deps import DatabaseSession, ManagerLogin
from app.api.errors import ApiError
from app.api.inputs import Day
from app.api.rostering.shifts.common import (
    find_shift,
    not_found,
)
from app.api.rostering.shifts.shapes import (
    ChangeOut,
    FreeForPositionOut,
    FreePersonOut,
    PersonToAskOut,
    ShiftOut,
    break_out,
    conflict_out,
    in_israel,
    shifts_out,
)
from app.models import CANCEL_NOTE_LENGTH, Employee
from app.services import tools
from app.services.rostering import (
    assignments,
    available,
    shift_changes,
    shift_inputs,
    shifts,
)
from app.services.rostering.draft_errors import ShiftIsDraftError, ShiftNotDraftError
from app.services.rostering.shift_inputs import ChangedShift, ChangedVehicles, NewShift

router = APIRouter()


def _vehicle_twice() -> ApiError:
    return ApiError(status.HTTP_409_CONFLICT, "vehicle_twice")


def _cancelled() -> ApiError:
    return ApiError(status.HTTP_409_CONFLICT, "shift_cancelled")


def _person(employee: Employee) -> dict[str, object]:
    return {
        "employee_id": employee.id,
        "first_name": employee.first_name,
        "last_name": employee.last_name,
    }


def _blocked(blockers: shift_changes.Blockers) -> ApiError:
    """Everything in the way, at once, so the manager can deal with it and save again."""
    return ApiError(
        status.HTTP_409_CONFLICT,
        "change_blocked",
        {
            "not_certified": [_person(employee) for employee in blockers.not_certified],
            "overlapping": [
                _person(overlap.employee)
                | {
                    "shift_id": overlap.shift.id,
                    "report_at": in_israel(overlap.shift.report_at).isoformat(),
                    "end_at": in_israel(overlap.shift.end_at).isoformat(),
                }
                for overlap in blockers.overlapping
            ],
            "too_many": [
                {
                    "job_role": group.job_role,
                    "remove": group.remove,
                    "people": [_person(employee) for employee in group.people],
                }
                for group in blockers.too_many
            ],
        },
    )


# Requests


@router.get("/weeks/{week_start}/shifts")
def list_week_shifts(
    week_start: Day, login: ManagerLogin, database: DatabaseSession
) -> list[ShiftOut]:
    """Every shift touching the week (`week_start` is a Sunday), by report time.

    Cancelled shifts are included, marked, with their notice and workers.
    """
    if week_start.weekday() != 6:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "not_a_week_start")
    return shifts_out(database, shifts.week_shifts(database, login.employee, week_start))


@router.get("/shifts/{shift_id}")
def get_shift(shift_id: int, login: ManagerLogin, database: DatabaseSession) -> ShiftOut:
    [result] = shifts_out(database, [find_shift(database, shift_id)])
    return result


@router.post("/shifts", status_code=status.HTTP_201_CREATED)
def create_shift(body: NewShift, login: ManagerLogin, database: DatabaseSession) -> ShiftOut:
    try:
        shift = shift_inputs.create(database, login.employee, body)
    except shift_inputs.UnknownThingError:
        raise not_found() from None
    except shift_inputs.TimesOutOfOrderError:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "times_out_of_order") from None
    except tools.RetiredToolError:
        raise ApiError(status.HTTP_409_CONFLICT, "tool_retired") from None
    except shifts.InvalidShiftError:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "tool_and_crew_required") from None
    except IntegrityError:
        # The same saved vehicle twice on one shift.
        raise _vehicle_twice() from None
    [result] = shifts_out(database, [shift])
    database.commit()
    return result


class CancelRequest(BaseModel):
    """What the manager calls the cancellation, and why (D34)."""

    model_config = ConfigDict(extra="forbid")

    kind: shifts.CancelLabel
    note: Annotated[str, Field(min_length=1, max_length=CANCEL_NOTE_LENGTH)]


@router.post("/shifts/{shift_id}/cancel")
def cancel_shift(
    shift_id: int,
    version: Annotated[int, Query()],
    body: CancelRequest,
    login: ManagerLogin,
    database: DatabaseSession,
) -> ShiftOut:
    """Keeps the shift, marked cancelled with its kind and description, frees everyone on
    it and takes it off the weekly plan. Returns how long before the report time it was
    cancelled, and who was on it.
    """
    shift = find_shift(database, shift_id, version)
    try:
        shifts.cancel_shift(database, login.employee, shift, body.kind, body.note)
    except shifts.InvalidCancelNoteError:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_cancel_note") from None
    except ShiftIsDraftError:
        raise ApiError(status.HTTP_409_CONFLICT, "shift_is_draft") from None
    database.flush()
    [result] = shifts_out(database, [shift])
    database.commit()
    return result


@router.get("/shifts/{shift_id}/free")
def free_for_shift(
    shift_id: int, login: ManagerLogin, database: DatabaseSession
) -> list[FreeForPositionOut]:
    """For a scramble shift: each empty position with who is free and qualified, best
    first, so the coordinator can ring them and then assign as usual. Nobody with a
    constraint, an absence or an overlapping shift then is listed.
    """
    shift = find_shift(database, shift_id)
    try:
        found = available.free_for_shift(database, login.employee, shift)
    except assignments.CancelledShiftError:
        raise _cancelled() from None
    return [
        FreeForPositionOut(
            slot_id=slot.id,
            job_role=slot.job_role,
            position=slot.position,
            people=[
                FreePersonOut(
                    employee_id=c.employee.id,
                    first_name=c.employee.first_name,
                    last_name=c.employee.last_name,
                    shifts_assigned=c.assigned,
                    shifts_wanted=c.wanted,
                    short_break=c.short_break,
                )
                for c in people
            ],
        )
        for slot, people in found
    ]


@router.post("/shifts/{shift_id}/hide", status_code=status.HTTP_204_NO_CONTENT)
def hide_shift(
    shift_id: int,
    version: Annotated[int, Query()],
    login: ManagerLogin,
    database: DatabaseSession,
) -> None:
    """Takes a cancelled shift off the weekly plan and its publication. It is kept,
    with who was on it, for their compensation.
    """
    shift = find_shift(database, shift_id, version)
    try:
        shifts.hide_shift(database, login.employee, shift)
    except shifts.ShiftNotCancelledError:
        raise ApiError(status.HTTP_409_CONFLICT, "shift_not_cancelled") from None
    database.commit()


@router.post("/shifts/{shift_id}/confirm")
def confirm_draft(
    shift_id: int,
    version: Annotated[int, Query()],
    login: ManagerLogin,
    database: DatabaseSession,
) -> ShiftOut:
    """Adds a draft shift to the weekly plan: workers see it from now on, and the people on
    it are told.
    """
    shift = find_shift(database, shift_id, version)
    try:
        shifts.confirm_draft(database, login.employee, shift)
    except ShiftNotDraftError:
        raise ApiError(status.HTTP_409_CONFLICT, "shift_not_draft") from None
    database.flush()
    [result] = shifts_out(database, [shift])
    database.commit()
    return result


@router.delete("/shifts/{shift_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_shift(
    shift_id: int,
    version: Annotated[int, Query()],
    login: ManagerLogin,
    database: DatabaseSession,
) -> None:
    """Only for a shift nobody was ever on, such as one entered by mistake. A draft goes with
    whoever was put on it, and nobody is told.
    """
    shift = find_shift(database, shift_id, version)
    try:
        shifts.delete_shift(database, login.employee, shift)
    except shifts.ShiftHasPeopleError:
        raise ApiError(status.HTTP_409_CONFLICT, "shift_has_people") from None
    except ShiftNotDraftError:
        # Added to the plan by someone else at this very moment.
        raise ApiError(status.HTTP_409_CONFLICT, "shift_not_draft") from None
    database.commit()


@router.put("/shifts/{shift_id}")
def change_shift(
    shift_id: int, body: ChangedShift, login: ManagerLogin, database: DatabaseSession
) -> ChangeOut:
    """Nobody is removed automatically. A change that cannot be saved answers
    `change_blocked` with who is in the way. A change of report or end time returns
    the people to ask, and applies to both shifts of a two-tool mission.
    """
    shift = find_shift(database, shift_id, body.version)
    try:
        change = shift_inputs.change(database, login.employee, shift, body)
    except shift_inputs.UnknownThingError:
        raise not_found() from None
    except shift_changes.ChangeBlockedError as error:
        raise _blocked(error.blockers) from None
    except shift_changes.SameToolError:
        raise ApiError(status.HTTP_409_CONFLICT, "same_tool_in_mission") from None
    except tools.RetiredToolError:
        raise ApiError(status.HTTP_409_CONFLICT, "tool_retired") from None
    except shift_changes.PartnerTimesError:
        raise ApiError(status.HTTP_409_CONFLICT, "partner_flight_outside_hours") from None
    except assignments.CancelledShiftError:
        raise _cancelled() from None
    except assignments.OverlapError:
        raise ApiError(status.HTTP_409_CONFLICT, "stale_data") from None
    except IntegrityError:
        raise _vehicle_twice() from None
    result = ChangeOut(
        shifts=shifts_out(database, change.shifts),
        to_ask=[
            PersonToAskOut(
                employee_id=person.employee.id,
                first_name=person.employee.first_name,
                last_name=person.employee.last_name,
                shift_id=person.shift.id,
                conflicts=[conflict_out(entry) for entry in person.conflicts],
                short_breaks=[break_out(found) for found in person.short_breaks],
            )
            for person in change.to_ask
        ],
    )
    database.commit()
    return result


@router.put("/shifts/{shift_id}/vehicles")
def change_vehicles(
    shift_id: int, body: ChangedVehicles, login: ManagerLogin, database: DatabaseSession
) -> ShiftOut:
    """Replace the shift's list of vehicles."""
    shift = find_shift(database, shift_id, body.version)
    try:
        shift_inputs.set_vehicles(database, login.employee, shift, body.vehicles)
    except shift_inputs.UnknownThingError:
        raise not_found() from None
    except assignments.CancelledShiftError:
        raise _cancelled() from None
    except IntegrityError:
        raise _vehicle_twice() from None
    [result] = shifts_out(database, [shift])
    database.commit()
    return result
