"""What a shift request answers with, and how it is built from the rows."""

from datetime import datetime, timedelta

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.local_time import LOCAL_ZONE
from app.models import (
    Absence,
    Assignment,
    Employee,
    EmployeeConstraint,
    JobRole,
    SequenceType,
    ShiftDemand,
    Vehicle,
    VehicleLicense,
)
from app.services.rostering import (
    assignments,
    shifts,
    swaps,
)
from app.services.rostering.shifts import Cancellation

# Responses


class PersonOut(BaseModel):
    employee_id: int
    first_name: str
    last_name: str


class PositionOut(BaseModel):
    slot_id: int
    job_role: JobRole
    position: int  # 1 is the lead: shift manager or technical lead
    person: PersonOut | None
    missing: bool  # shown in red as "חסר"
    swap_requested: bool  # the person on it asked to be replaced
    lodging: bool  # a room is paid for; shown to managers and to the person themselves


class ShiftVehicleOut(BaseModel):
    id: int
    license_required: VehicleLicense
    vehicle_id: int | None  # empty until a saved vehicle is chosen
    vehicle_name: str | None
    note: str | None


class CancelledWorkerOut(BaseModel):
    employee_id: int
    first_name: str
    last_name: str
    job_role: JobRole
    position: int


class CancellationOut(BaseModel):
    cancelled_at: datetime
    # How long before the report time it was cancelled, for the workers' compensation.
    # Negative if the shift had already started.
    notice_minutes: int
    # "ביטול 12" under 12 hours (or after the start), "ביטול 24" under 24, else "מבוטלת".
    label: shifts.CancelLabel
    workers: list[CancelledWorkerOut]


class ShiftOut(BaseModel):
    id: int
    version: int
    shift_type_id: int | None
    tool_id: int
    tool_name: str
    tool_color: str
    sequence_type: SequenceType
    is_scramble: bool
    # Added after the week was published and not in the plan yet: only managers see it.
    is_draft: bool
    site_id: int | None
    location: str
    project_number: str | None
    notes: str | None
    report_at: datetime
    takeoff_at: datetime
    landing_at: datetime
    end_at: datetime
    joint_mission_id: int | None
    positions: list[PositionOut]
    vehicles: list[ShiftVehicleOut]
    cancellation: CancellationOut | None
    # For a shift not cancelled: the kind the cancel dialog pre-selects (D34).
    suggested_cancel_kind: shifts.CancelLabel | None


class FreePersonOut(PersonOut):
    shifts_assigned: int
    shifts_wanted: int
    short_break: bool  # less than 12 hours of rest: needs the person's agreement


class FreeForPositionOut(BaseModel):
    slot_id: int
    job_role: JobRole
    position: int
    people: list[FreePersonOut]


class ConflictOut(BaseModel):
    kind: str  # "constraint" or "absence"
    start_at: datetime
    end_at: datetime
    reason: str


class ShortBreakOut(BaseModel):
    other_shift_id: int
    minutes: int
    level: str  # "red" under 6 hours, "yellow" under 12


class PersonToAskOut(PersonOut):
    shift_id: int
    # Empty when nothing is entered for that time. They still need to be asked.
    conflicts: list[ConflictOut]
    short_breaks: list[ShortBreakOut]


class ChangeOut(BaseModel):
    # The changed shift, followed by the other shift of its mission if its hours moved.
    shifts: list[ShiftOut]
    # After a change of report or end time: who the manager has to ask.
    to_ask: list[PersonToAskOut]


def in_israel(moment: datetime) -> datetime:
    return moment.astimezone(LOCAL_ZONE)


def _minutes(span: timedelta) -> int:
    return int(span.total_seconds() // 60)


def _people(database: Session, ids: set[int]) -> dict[int, Employee]:
    if not ids:
        return {}
    found = database.scalars(select(Employee).where(Employee.id.in_(ids)))
    return {employee.id: employee for employee in found}


def _cancellation_out(
    cancellation: Cancellation | None, people: dict[int, Employee]
) -> CancellationOut | None:
    if cancellation is None:
        return None
    return CancellationOut(
        cancelled_at=in_israel(cancellation.cancelled_at),
        notice_minutes=_minutes(cancellation.notice),
        label=cancellation.label,
        workers=[
            CancelledWorkerOut(
                employee_id=worker.employee_id,
                first_name=people[worker.employee_id].first_name,
                last_name=people[worker.employee_id].last_name,
                job_role=worker.job_role,
                position=worker.position,
            )
            for worker in cancellation.workers
        ],
    )


def shifts_out(
    database: Session, rows: list[ShiftDemand], *, lodging_only_of: int | None = None
) -> list[ShiftOut]:
    """Built with one query per kind of row, not one per shift.

    Lodging is shown for everyone, as managers see it. A worker-facing caller passes
    `lodging_only_of`, the worker's own id: a room is paid compensation, so others' stays hidden.
    """
    shift_ids = [shift.id for shift in rows]
    on_shifts = (
        list(database.scalars(select(Assignment).where(Assignment.shift_demand_id.in_(shift_ids))))
        if shift_ids
        else []
    )
    by_slot = {assignment.roster_slot_id: assignment for assignment in on_shifts}
    cancellations = shifts.cancellations_of(database, rows)
    swapping = swaps.open_slot_ids(database, shift_ids)
    person_ids = {a.employee_id for a in on_shifts} | {
        worker.employee_id
        for cancellation in cancellations.values()
        for worker in cancellation.workers
    }
    people = _people(database, person_ids)
    vehicle_ids = {v.vehicle_id for shift in rows for v in shift.vehicles if v.vehicle_id}
    vehicles = (
        {v.id: v for v in database.scalars(select(Vehicle).where(Vehicle.id.in_(vehicle_ids)))}
        if vehicle_ids
        else {}
    )

    result = []
    for shift in rows:
        positions = []
        for slot in shift.slots:
            assignment = by_slot.get(slot.id)
            person = None if assignment is None else people[assignment.employee_id]
            positions.append(
                PositionOut(
                    slot_id=slot.id,
                    job_role=slot.job_role,
                    position=slot.position,
                    person=None
                    if person is None
                    else PersonOut(
                        employee_id=person.id,
                        first_name=person.first_name,
                        last_name=person.last_name,
                    ),
                    missing=person is None and shift.cancelled_at is None,
                    swap_requested=slot.id in swapping,
                    lodging=assignment is not None
                    and assignment.lodging
                    and (lodging_only_of is None or assignment.employee_id == lodging_only_of),
                )
            )
        result.append(
            ShiftOut(
                id=shift.id,
                version=shift.version,
                shift_type_id=shift.shift_type_id,
                tool_id=shift.tool_id,
                tool_name=shift.tool.name,
                tool_color=shift.tool.color,
                sequence_type=shift.sequence_type,
                is_scramble=shift.is_scramble,
                is_draft=shift.draft_at is not None,
                site_id=shift.site_id,
                location=shift.location,
                project_number=shift.project_number,
                notes=shift.notes,
                report_at=in_israel(shift.report_at),
                takeoff_at=in_israel(shift.takeoff_at),
                landing_at=in_israel(shift.landing_at),
                end_at=in_israel(shift.end_at),
                joint_mission_id=shift.joint_mission_id,
                positions=positions,
                vehicles=[
                    ShiftVehicleOut(
                        id=v.id,
                        license_required=v.license_required,
                        vehicle_id=v.vehicle_id,
                        vehicle_name=None if v.vehicle_id is None else vehicles[v.vehicle_id].name,
                        note=v.note,
                    )
                    for v in shift.vehicles
                ],
                cancellation=_cancellation_out(cancellations.get(shift.id), people),
                suggested_cancel_kind=None
                if shift.cancelled_at is not None
                else shifts.suggested_cancel_kind(shift),
            )
        )
    return result


def conflict_out(entry: EmployeeConstraint | Absence) -> ConflictOut:
    return ConflictOut(
        kind="absence" if isinstance(entry, Absence) else "constraint",
        start_at=in_israel(entry.start_at),
        end_at=in_israel(entry.end_at),
        reason=entry.reason,
    )


def break_out(found: assignments.ShortBreak) -> ShortBreakOut:
    return ShortBreakOut(
        other_shift_id=found.other_shift_id,
        minutes=_minutes(found.length),
        level=found.level,
    )
