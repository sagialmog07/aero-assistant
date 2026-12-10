"""What happens around a week's deadline for sending constraints (spec: weekly flow)."""

from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import local_time
from app.models import Employee, PermissionRole
from app.services import jobs
from app.services.messaging.notifications import notify

# Managers hear about people who have not sent this long before the deadline.
REMINDER_BEFORE = timedelta(hours=2)
REMINDER_JOB = "deadline_reminder"


def deadline_changed(session: Session, week_start: date, deadline: datetime) -> None:
    """Tell employees the new deadline now, and plan the managers' reminder."""
    key = f"{REMINDER_JOB}:{week_start.isoformat()}"
    now = local_time.now()
    if deadline <= now:
        jobs.cancel(session, key)  # already over: nothing to announce or remind about
        return
    employees = session.scalars(
        select(Employee.id).where(
            Employee.permission_role != PermissionRole.MANAGER, Employee.deactivated_at.is_(None)
        )
    )
    values = {
        "week_start": week_start.isoformat(),
        "deadline": deadline.astimezone(local_time.LOCAL_ZONE).isoformat(),
    }
    notify(session, employees, "deadline_set", values)
    jobs.enqueue(
        session,
        REMINDER_JOB,
        {"week_start": week_start.isoformat()},
        max(now, deadline - REMINDER_BEFORE),
        key=key,
    )
