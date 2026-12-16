"""Today, for the home screen: today's shifts with who is on them, and today's office work.

A shift belongs to the day it reports, so one that runs past midnight is shown on the day it
starts. A general manager sees the plan as it is; a worker sees today only once the week is
published, as with the published roster. Functions only read.
"""

from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import local_time
from app.models import Employee, OfficeAssignment, OfficeDuty, ShiftDemand
from app.services.planning import publication
from app.services.rostering.shifts import week_shifts_public


@dataclass(frozen=True)
class OfficeToday:
    duty: OfficeDuty
    people: list[str]


def is_published(session: Session, day: date) -> bool:
    return publication.get_publication(session, local_time.week_start_of(day)) is not None


def shifts_of_day(session: Session, day: date, *, drafts: bool = False) -> list[ShiftDemand]:
    """The day's shifts by report time, cancelled ones included (they carry their mark).

    `drafts` adds the shifts a manager has not added to the plan yet: for managers only.
    """
    week = week_shifts_public(session, local_time.week_start_of(day), drafts=drafts)
    return [
        shift for shift in week if shift.report_at.astimezone(local_time.LOCAL_ZONE).date() == day
    ]


def office_of_day(session: Session, day: date) -> list[OfficeToday]:
    """The day's office posts by start time, each with the names of who fills it."""
    begins = local_time.start_of_day(day)
    ends = local_time.start_of_day(day + timedelta(days=1))
    duties = list(
        session.scalars(
            select(OfficeDuty)
            .where(OfficeDuty.start_at >= begins, OfficeDuty.start_at < ends)
            .order_by(OfficeDuty.start_at, OfficeDuty.job_role, OfficeDuty.id)
        )
    )
    names: dict[int, list[str]] = {duty.id: [] for duty in duties}
    if duties:
        rows = session.execute(
            select(OfficeAssignment.office_duty_id, Employee.first_name, Employee.last_name)
            .join(Employee, Employee.id == OfficeAssignment.employee_id)
            .where(OfficeAssignment.office_duty_id.in_(names))
            .order_by(Employee.first_name, Employee.last_name, Employee.id)
        )
        for duty_id, first, last in rows:
            names[duty_id].append(f"{first} {last}")
    return [OfficeToday(duty, names[duty.id]) for duty in duties]
