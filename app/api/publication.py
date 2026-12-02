"""Roster publication: publish a week and let employees read the published roster."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Path, Query, status
from pydantic import BaseModel

from app import local_time
from app.api.deps import DatabaseSession, ManagerLogin, ReadyLogin
from app.api.errors import ApiError
from app.api.inputs import Day, Limit
from app.api.shifts import ShiftOut, _shifts_out
from app.models import JobRole, Platform, RosterPublication
from app.services import publication
from app.services.shifts import week_shifts_public
from app.services.weeks import NotAWeekStartError

router = APIRouter(tags=["managers"])
any_user_router = APIRouter(tags=["roster"])


class PublicationOut(BaseModel):
    week_start: Day
    published_at: datetime
    published_by_id: int


class VersionEntry(BaseModel):
    number: int
    published_at: datetime
    published_by_name: str
    # The scheduler run the week had then, and its seed. Empty if filled by hand only.
    schedule_run_id: int | None
    seed: int | None


class VersionPage(BaseModel):
    versions: list[VersionEntry]
    next_before: int | None


class VersionPosition(BaseModel):
    job_role: JobRole
    position: int
    employee_id: int | None  # empty: the position was missing
    employee_name: str | None


class VersionShift(BaseModel):
    shift_id: int
    platform: Platform
    location: str
    report_at: datetime
    end_at: datetime
    cancelled: bool
    positions: list[VersionPosition]


class VersionOut(BaseModel):
    number: int
    shifts: list[VersionShift]


def _pub_out(pub: RosterPublication) -> PublicationOut:
    return PublicationOut(
        week_start=pub.week_start,
        published_at=pub.published_at.astimezone(local_time.LOCAL_ZONE),
        published_by_id=pub.published_by_id,
    )


@router.post("/weeks/{week_start}/publish", status_code=status.HTTP_200_OK)
def publish_roster(
    week_start: Day, login: ManagerLogin, database: DatabaseSession
) -> PublicationOut:
    """Publish the roster for a week, making it visible to all employees."""
    if week_start.weekday() != 6:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "not_a_week_start")
    pub = publication.publish_week(database, login.employee, week_start)
    result = _pub_out(pub)
    database.commit()
    return result


@router.get("/weeks/{week_start}/publications")
def list_publication_versions(
    week_start: Day,
    login: ManagerLogin,
    database: DatabaseSession,
    limit: Limit = 50,
    before: Annotated[int | None, Query(ge=1)] = None,
) -> VersionPage:
    """Every time the week was published, newest first."""
    # One more than asked for shows whether another page exists.
    found = publication.versions(
        database, login.employee, week_start, limit=limit + 1, before=before
    )
    entries = [
        VersionEntry(
            number=version.number,
            published_at=version.published_at.astimezone(local_time.LOCAL_ZONE),
            published_by_name=f"{person.first_name} {person.last_name}",
            schedule_run_id=version.schedule_run_id,
            seed=seed,
        )
        for version, person, seed in found[:limit]
    ]
    return VersionPage(
        versions=entries, next_before=entries[-1].number if len(found) > limit else None
    )


@router.get("/weeks/{week_start}/publications/{number}")
def get_publication_version(
    week_start: Day,
    number: Annotated[int, Path(ge=1)],
    login: ManagerLogin,
    database: DatabaseSession,
) -> VersionOut:
    """The week exactly as that publish showed it."""
    found = publication.version(database, login.employee, week_start, number)
    if found is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found")
    names = publication.names_in(database, found.roster)
    shifts = [
        VersionShift(
            **{key: value for key, value in shift.items() if key != "positions"},
            positions=[
                VersionPosition(**position, employee_name=names.get(position["employee_id"]))
                for position in shift["positions"]
            ],
        )
        for shift in found.roster
    ]
    return VersionOut(number=found.number, shifts=shifts)


@any_user_router.get("/weeks/{week_start}/publication")
def get_publication(
    week_start: Day, login: ReadyLogin, database: DatabaseSession
) -> PublicationOut:
    """Return the publication record for a week, or 404 if not yet published."""
    if week_start.weekday() != 6:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "not_a_week_start")
    pub = publication.get_publication(database, week_start)
    if pub is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found")
    return _pub_out(pub)


@any_user_router.get("/weeks/{week_start}/public-shifts")
def list_public_shifts(
    week_start: Day, login: ReadyLogin, database: DatabaseSession
) -> list[ShiftOut]:
    """The week's roster — only available after the manager has published it."""
    if week_start.weekday() != 6:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "not_a_week_start")
    pub = publication.get_publication(database, week_start)
    if pub is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_published")
    try:
        rows = week_shifts_public(database, week_start)
    except NotAWeekStartError:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "not_a_week_start") from None
    return _shifts_out(database, rows)
