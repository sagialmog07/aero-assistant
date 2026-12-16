"""Who is on a shift: assigning and removing people, a shared lead, and two-tool
missions. General managers only.
"""

from typing import Annotated

from fastapi import APIRouter, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import DatabaseSession, ManagerLogin
from app.api.errors import ApiError
from app.api.rostering.shifts.common import (
    ASSIGNMENT_REFUSALS,
    assignment_refusal,
    find_shift,
    not_found,
)
from app.api.rostering.shifts.shapes import (
    ShiftOut,
    shifts_out,
)
from app.models import (
    Assignment,
    Employee,
    JointMission,
    RosterSlot,
    ShiftDemand,
)
from app.services.rostering import (
    assignments,
    missions,
)

router = APIRouter()


def _slot(database: Session, shift: ShiftDemand, slot_id: int) -> RosterSlot:
    slot = database.get(RosterSlot, slot_id)
    if slot is None or slot.shift_demand_id != shift.id:
        raise not_found()
    return slot


@router.delete("/shifts/{shift_id}/positions/{slot_id}/person")
def remove_person(
    shift_id: int,
    slot_id: int,
    employee_id: Annotated[int, Query()],
    login: ManagerLogin,
    database: DatabaseSession,
) -> list[ShiftOut]:
    """Take a person off a position, which then shows as missing.

    `employee_id` is who the screen showed there, so that someone else who was put there
    in the meantime is not removed. Removing a lead who also leads the other shift of
    a mission removes them from both; every changed shift is returned.
    """
    shift = find_shift(database, shift_id)
    assignment = database.scalars(
        select(Assignment).where(
            Assignment.shift_demand_id == shift.id, Assignment.roster_slot_id == slot_id
        )
    ).first()
    if assignment is None:
        raise not_found()
    if assignment.employee_id != employee_id:
        raise ApiError(status.HTTP_409_CONFLICT, "stale_data")
    copies = database.scalars(
        select(Assignment.shift_demand_id).where(Assignment.shared_with_id == assignment.id)
    ).all()
    assignments.unassign(database, login.employee, assignment)
    changed = [shift, *(database.get_one(ShiftDemand, other) for other in copies)]
    result = shifts_out(database, changed)
    database.commit()
    return result


# Putting people on shifts


class NewAssignment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: int
    # Set after the manager saw the warnings of a `needs_confirmation` answer.
    confirm_unavailable: bool = False
    # A short break needs both: the manager confirms, and records that the worker agreed.
    confirm_short_break: bool = False
    worker_agreed: bool = False


@router.post("/shifts/{shift_id}/positions/{slot_id}/person")
def assign_person(
    shift_id: int,
    slot_id: int,
    body: NewAssignment,
    login: ManagerLogin,
    database: DatabaseSession,
) -> ShiftOut:
    """Put a person on an empty position.

    A constraint, absence or short break answers `needs_confirmation` with the details.
    """
    shift = find_shift(database, shift_id)
    slot = _slot(database, shift, slot_id)
    employee = database.get(Employee, body.employee_id)
    if employee is None:
        raise not_found()
    try:
        assignments.assign(
            database,
            login.employee,
            slot,
            employee,
            confirm_unavailable=body.confirm_unavailable,
            confirm_short_break=body.confirm_short_break,
            worker_agreed=body.worker_agreed,
        )
    except ASSIGNMENT_REFUSALS as error:
        raise assignment_refusal(error) from None
    [result] = shifts_out(database, [shift])
    database.commit()
    return result


class LodgingChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Who the screen showed on the position, so that a person put there since is not changed.
    employee_id: int
    lodging: bool


@router.put("/shifts/{shift_id}/positions/{slot_id}/lodging")
def change_lodging(
    shift_id: int,
    slot_id: int,
    body: LodgingChange,
    login: ManagerLogin,
    database: DatabaseSession,
) -> ShiftOut:
    """Give the person on a position a paid room (לינה), or take it back."""
    shift = find_shift(database, shift_id)
    assignment = database.scalars(
        select(Assignment).where(
            Assignment.shift_demand_id == shift.id, Assignment.roster_slot_id == slot_id
        )
    ).first()
    if assignment is None:
        raise not_found()
    if assignment.employee_id != body.employee_id:
        raise ApiError(status.HTTP_409_CONFLICT, "stale_data")
    assignments.set_lodging(database, login.employee, assignment, body.lodging)
    [result] = shifts_out(database, [shift])
    database.commit()
    return result


class SharedLead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # The person who already leads the other shift of the mission.
    employee_id: int
    confirm_unavailable: bool = False


@router.post("/shifts/{shift_id}/positions/{slot_id}/shared-lead")
def share_lead(
    shift_id: int,
    slot_id: int,
    body: SharedLead,
    login: ManagerLogin,
    database: DatabaseSession,
) -> ShiftOut:
    """Approve the person leading the other shift of a mission to lead this one too."""
    shift = find_shift(database, shift_id)
    slot = _slot(database, shift, slot_id)
    original = database.scalars(
        select(Assignment)
        .join(ShiftDemand, ShiftDemand.id == Assignment.shift_demand_id)
        .where(
            Assignment.employee_id == body.employee_id,
            Assignment.shared_with_id.is_(None),
            ShiftDemand.id != shift.id,
            ShiftDemand.joint_mission_id == shift.joint_mission_id,
        )
    ).first()
    if shift.joint_mission_id is None or original is None:
        raise ApiError(status.HTTP_409_CONFLICT, "not_the_same_mission")
    try:
        missions.share_lead(
            database,
            login.employee,
            original,
            slot,
            confirm_unavailable=body.confirm_unavailable,
        )
    except missions.SharedLeadError as error:
        raise ApiError(status.HTTP_409_CONFLICT, error.code) from None
    except ASSIGNMENT_REFUSALS as error:
        raise assignment_refusal(error) from None
    [result] = shifts_out(database, [shift])
    database.commit()
    return result


# Two-tool missions


class NewMission(BaseModel):
    model_config = ConfigDict(extra="forbid")

    shift_ids: list[int] = Field(min_length=2, max_length=2)


@router.post("/missions", status_code=status.HTTP_201_CREATED)
def link_shifts(body: NewMission, login: ManagerLogin, database: DatabaseSession) -> list[ShiftOut]:
    """Join two shifts into one mission: different tools, same report and end."""
    first, second = (find_shift(database, shift_id) for shift_id in body.shift_ids)
    try:
        missions.link_shifts(database, login.employee, first, second)
    except missions.InvalidMissionError as error:
        raise ApiError(status.HTTP_409_CONFLICT, error.code) from None
    except IntegrityError:
        raise ApiError(status.HTTP_409_CONFLICT, "stale_data") from None
    result = shifts_out(database, [first, second])
    database.commit()
    return result


@router.delete("/missions/{mission_id}")
def unlink_shifts(
    mission_id: int, login: ManagerLogin, database: DatabaseSession
) -> list[ShiftOut]:
    """Make the two shifts ordinary again. A shared lead has to be removed first."""
    mission = database.get(JointMission, mission_id)
    if mission is None:
        raise not_found()
    linked = list(
        database.scalars(
            select(ShiftDemand)
            .where(ShiftDemand.joint_mission_id == mission.id)
            .order_by(ShiftDemand.id)
        )
    )
    try:
        missions.unlink_shifts(database, login.employee, mission)
    except missions.SharedLeadError as error:
        raise ApiError(status.HTTP_409_CONFLICT, error.code) from None
    result = shifts_out(database, linked)
    database.commit()
    return result
