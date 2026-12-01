"""Roster publication: publish a week and let employees read the published roster."""

from datetime import datetime

from fastapi import APIRouter, status
from pydantic import BaseModel

from app.api.deps import DatabaseSession, ManagerLogin, ReadyLogin
from app.api.errors import ApiError
from app.api.inputs import Day
from app.api.shifts import ShiftOut, _shifts_out
from app.models import RosterPublication
from app.services import audit, publication
from app.services.audit import Action, Subject
from app.services.shifts import week_shifts_public
from app.services.weeks import NotAWeekStartError

router = APIRouter(tags=["managers"])
any_user_router = APIRouter(tags=["roster"])


class PublicationOut(BaseModel):
    week_start: Day
    published_at: datetime
    published_by_id: int


def _pub_out(pub: RosterPublication) -> PublicationOut:
    from app import local_time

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
    audit.record(
        database,
        Action.ROSTER_PUBLISHED,
        login.employee,
        Subject.ROSTER,
        subject_name=str(week_start),
    )
    database.commit()
    return _pub_out(pub)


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
