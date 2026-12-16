"""The weekly recap: one read for the managers' summary screen."""

from fastapi import APIRouter, status

from app.api.deps import DatabaseSession, ManagerLogin
from app.api.errors import ApiError
from app.api.inputs import Day
from app.services.planning import recap
from app.services.planning.weeks import NotAWeekStartError, require_week_start

router = APIRouter(tags=["managers"])


@router.get("/weeks/{week_start}/recap")
def week_recap(week_start: Day, login: ManagerLogin, database: DatabaseSession) -> recap.Recap:
    try:
        require_week_start(week_start)
    except NotAWeekStartError:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "not_a_week_start") from None
    return recap.week_recap(database, login.employee, week_start)
