"""A scramble shift (משמרת הזנקה): one that was not in the weekly plan and came up suddenly.

Everyone who could fill a position nobody holds is told at once: certified for the tool in
that job role, and flagged as a lead for the lead position. A constraint does not stop the
message: the person may be able to come anyway. Not told: people who do not fit any empty
position, who have left, the general managers, and whoever created the shift.

Functions flush but do not commit.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import local_time
from app.models import Assignment, Employee, ShiftDemand
from app.scheduler.rules import qualifies
from app.services.notifications import notify
from app.services.roster_notices import shift_values
from app.services.scheduling import may_be_suggested, schedulable_people


def people_to_tell(session: Session, shift: ShiftDemand, creator: Employee) -> list[int]:
    """Qualified for at least one position nobody holds, whatever their constraints."""
    held = set(
        session.scalars(
            select(Assignment.roster_slot_id).where(Assignment.shift_demand_id == shift.id)
        )
    )
    empty = [slot for slot in shift.slots if slot.id not in held]
    return [
        employee.id
        for employee in schedulable_people(session, lock=False)
        if employee.id != creator.id
        and may_be_suggested(employee)
        and any(
            qualifies(employee, slot.job_role.value, shift.tool_id, lead=slot.position == 1)
            for slot in empty
        )
    ]


def announce(session: Session, creator: Employee, shift: ShiftDemand) -> list[int]:
    """Tell the people who could come. Nothing for a shift that has already started.

    Returns who was told.
    """
    if shift.cancelled_at is not None or shift.report_at <= local_time.now():
        return []
    told = people_to_tell(session, shift, creator)
    notify(
        session,
        told,
        "scramble_shift",
        {**shift_values(shift), "tool_name": shift.tool.name},
    )
    return told
