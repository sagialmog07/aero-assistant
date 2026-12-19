"""Today on the home screen, for everyone signed in."""

from datetime import date, datetime

from fastapi import APIRouter
from pydantic import BaseModel

from app import local_time
from app.api.deps import DatabaseSession, ReadyLogin
from app.api.rostering.shifts.shapes import ShiftOut, in_israel, shifts_out
from app.models import JobRole, PermissionRole
from app.services.planning import today

router = APIRouter(tags=["roster"])


class TodayOfficeOut(BaseModel):
    duty_id: int
    job_role: JobRole
    headcount: int
    project_number: str | None
    start_at: datetime
    end_at: datetime
    people: list[str]


class TodayOut(BaseModel):
    day: date
    # False for a worker while the week is not published: then the lists are empty.
    published: bool
    shifts: list[ShiftOut]
    office: list[TodayOfficeOut]


@router.get("/today")
def get_today(login: ReadyLogin, database: DatabaseSession) -> TodayOut:
    """Today's shifts with who is on them, and today's office work. A worker sees them only
    once the week is published; a general manager always does.
    """
    day = local_time.today()
    published = today.is_published(database, day)
    manager = login.employee.permission_role == PermissionRole.MANAGER
    if not (manager or published):
        return TodayOut(day=day, published=False, shifts=[], office=[])
    # As on the published roster: a worker sees only their own room.
    shifts = shifts_out(
        database,
        today.shifts_of_day(database, day, drafts=manager),
        lodging_only_of=None if manager else login.employee.id,
    )
    office = [
        TodayOfficeOut(
            duty_id=entry.duty.id,
            job_role=entry.duty.job_role,
            headcount=entry.duty.headcount,
            project_number=entry.duty.project_number,
            start_at=in_israel(entry.duty.start_at),
            end_at=in_israel(entry.duty.end_at),
            people=entry.people,
        )
        for entry in today.office_of_day(database, day)
    ]
    return TodayOut(day=day, published=published, shifts=shifts, office=office)
