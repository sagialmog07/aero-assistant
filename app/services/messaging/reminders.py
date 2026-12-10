"""The handlers of timed jobs. The worker imports this module, which registers them."""

from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from app import local_time
from app.services import jobs
from app.services.messaging.deadline_notices import REMINDER_JOB
from app.services.messaging.notifications import manager_ids, notify
from app.services.planning.submissions import submission_status
from app.services.planning.weeks import find_deadline

# Names listed in one message; the constraints screen shows everyone.
NAMES_SHOWN = 10


@jobs.handler(REMINDER_JOB)
def remind_managers(session: Session, payload: dict[str, Any]) -> None:
    week_start = date.fromisoformat(payload["week_start"])
    deadline = find_deadline(session, week_start)
    # The worker may run late, for example after the server was down.
    if deadline is None or deadline.edit_deadline <= local_time.now():
        return
    missing = submission_status(session, week_start).missing
    if not missing:
        return
    notify(
        session,
        manager_ids(session),
        "not_submitted",
        {
            "week_start": week_start.isoformat(),
            "count": len(missing),
            "names": [f"{p.first_name} {p.last_name}" for p in missing[:NAMES_SHOWN]],
        },
    )
