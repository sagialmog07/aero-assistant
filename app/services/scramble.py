"""A scramble shift (משמרת הזנקה): one that was not in the weekly plan and came up suddenly.

Everyone certified for the shift's tool, as operator or technician, is told at once, so
that someone free can volunteer by phone. A constraint does not stop the message: the
person may be able to come anyway. Not told: people who are not certified, who have left,
the general managers, and whoever created the shift.

Functions flush but do not commit.
"""

from sqlalchemy.orm import Session

from app import local_time
from app.models import Employee, ShiftDemand
from app.scheduler.rules import certified
from app.services.notifications import notify
from app.services.roster_notices import shift_values
from app.services.scheduling import may_be_suggested, schedulable_people


def people_to_tell(session: Session, shift: ShiftDemand, creator: Employee) -> list[int]:
    """Certified for the tool in either job role, whatever their constraints."""
    return [
        employee.id
        for employee in schedulable_people(session, lock=False)
        if employee.id != creator.id
        and may_be_suggested(employee)
        and certified(employee, shift.tool_id)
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
