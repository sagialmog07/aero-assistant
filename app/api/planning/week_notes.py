"""The week's notes (דגשים לשבוע) on the home screen."""

from datetime import date, datetime

from fastapi import APIRouter, status
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError

from app.api.deps import DatabaseSession, ManagerLogin, ReadyLogin
from app.api.errors import ApiError
from app.services.inputs import Day
from app.services.planning import week_notes
from app.services.planning.weeks import NotAWeekStartError
from app.services.record_inputs import WeekNotesIn

router = APIRouter(tags=["roster"])
managers_router = APIRouter(tags=["managers"])


class WeekNotesOut(BaseModel):
    week_start: date
    text: str
    # 0 while the week has no notes.
    version: int
    updated_at: datetime | None


def _out(notes: week_notes.Notes) -> WeekNotesOut:
    return WeekNotesOut(
        week_start=notes.week_start,
        text=notes.text,
        version=notes.version,
        updated_at=notes.updated_at,
    )


def _not_a_week() -> ApiError:
    return ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "not_a_week_start")


@router.get("/weeks/{week_start}/notes")
def read_week_notes(week_start: Day, login: ReadyLogin, database: DatabaseSession) -> WeekNotesOut:
    """The week's notes, for everyone signed in. Empty, with version 0, if none were written."""
    try:
        return _out(week_notes.read(database, week_start))
    except NotAWeekStartError:
        raise _not_a_week() from None


@managers_router.put("/weeks/{week_start}/notes")
def write_week_notes(
    week_start: Day, body: WeekNotesIn, login: ManagerLogin, database: DatabaseSession
) -> WeekNotesOut:
    """Replace the week's notes. Managers only; a stale `version` gets 409."""
    try:
        notes = week_notes.write(
            database, login.employee, week_start, body.text, version=body.version
        )
        result = _out(notes)
        database.commit()
    except NotAWeekStartError:
        raise _not_a_week() from None
    except IntegrityError as error:
        # Another manager wrote the first notes of the week a moment ago.
        if "uq_week_note_week_start" in str(error.orig):
            raise ApiError(status.HTTP_409_CONFLICT, "stale_data") from None
        raise
    return result
