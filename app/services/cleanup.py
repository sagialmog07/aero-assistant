"""The nightly cleanup (spec: retention). Personal data, audit rows and login records are kept
two years, and a login unused for 400 days is removed.

Employees, vehicles and their kilometer readings stay: they are the department's records,
and a vehicle's current reading is one of those rows.
"""

import logging
from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy import CursorResult, delete, exists, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from sqlalchemy.sql.dml import Delete

from app import local_time
from app.models import (
    Absence,
    AgentAction,
    AgentGrant,
    AgentRequest,
    AgentToken,
    AuditEntry,
    CancelledAssignment,
    ContractShortfallApproval,
    DayPreference,
    EmployeeConstraint,
    Job,
    JointMission,
    LoginRecord,
    Notification,
    OfficeDuty,
    RosterPublication,
    RosterPublicationVersion,
    SchedulePriority,
    ScheduleRun,
    ShiftDemand,
    Sortie,
    UserSession,
    WeekDeadline,
    WeeklySubmission,
)
from app.services import agent_access, agent_actions, jobs
from app.services.planning import drafts
from app.services.rostering import swap_close

JOB = "nightly_cleanup"
# Quiet hour in Israel.
AT = time(3, 0)
UNUSED_SESSION = timedelta(days=400)

logger = logging.getLogger(__name__)


def two_years_before(moment: datetime) -> datetime:
    local = moment.astimezone(local_time.LOCAL_ZONE)
    # 29 February has no twin two years earlier.
    day = 28 if (local.month, local.day) == (2, 29) else local.day
    return local.replace(year=local.year - 2, day=day)


def remove_old_data(session: Session) -> dict[str, int]:
    """Delete what is older than the spec keeps. Returns how many rows of each kind."""
    now = local_time.now()
    cutoff = two_years_before(now)
    # A week goes once all of it is older than the cutoff.
    last_old_week: date = cutoff.date() - timedelta(days=7)
    old_shifts = select(ShiftDemand.id).where(ShiftDemand.end_at < cutoff)
    # In this order: a row goes before whatever it points at.
    steps: list[tuple[str, Delete]] = [
        (
            "cancellations",
            delete(CancelledAssignment).where(CancelledAssignment.shift_demand_id.in_(old_shifts)),
        ),
        # The people on an office duty go with it.
        ("office duties", delete(OfficeDuty).where(OfficeDuty.end_at < cutoff)),
        ("sorties", delete(Sortie).where(Sortie.shift_demand_id.in_(old_shifts))),
        # Assignments, positions and shift vehicles go with their shift.
        ("shifts", delete(ShiftDemand).where(ShiftDemand.end_at < cutoff)),
        (
            "missions",
            delete(JointMission).where(
                ~exists().where(ShiftDemand.joint_mission_id == JointMission.id)
            ),
        ),
        (
            "publish versions",
            delete(RosterPublicationVersion).where(
                RosterPublicationVersion.week_start <= last_old_week
            ),
        ),
        (
            "publications",
            delete(RosterPublication).where(RosterPublication.week_start <= last_old_week),
        ),
        (
            "contract approvals",
            delete(ContractShortfallApproval).where(
                ContractShortfallApproval.week_start <= last_old_week
            ),
        ),
        (
            "weekly priorities",
            delete(SchedulePriority).where(SchedulePriority.week_start <= last_old_week),
        ),
        ("scheduler runs", delete(ScheduleRun).where(ScheduleRun.week_start <= last_old_week)),
        ("constraints", delete(EmployeeConstraint).where(EmployeeConstraint.end_at < cutoff)),
        ("preferences", delete(DayPreference).where(DayPreference.day < cutoff.date())),
        (
            "weeks sent",
            delete(WeeklySubmission).where(WeeklySubmission.week_start <= last_old_week),
        ),
        ("deadlines", delete(WeekDeadline).where(WeekDeadline.week_start <= last_old_week)),
        ("absences", delete(Absence).where(Absence.end_at < cutoff)),
        ("messages", delete(Notification).where(Notification.created_at < cutoff)),
        ("failed jobs", delete(Job).where(Job.failed_at < cutoff)),
        # By the database's clock, which its triggers use to refuse earlier deletion.
        (
            "audit rows",
            delete(AuditEntry).where(AuditEntry.at < func.now() - text("interval '2 years'")),
        ),
        # Likewise by the database's clock: its trigger refuses an earlier deletion.
        (
            "login records",
            delete(LoginRecord).where(LoginRecord.at < func.now() - text("interval '2 years'")),
        ),
        ("sessions", delete(UserSession).where(UserSession.last_used_at < now - UNUSED_SESSION)),
        (
            "agent actions",
            delete(AgentAction).where(AgentAction.expires_at <= now - agent_actions.KEPT),
        ),
        ("agent tokens", delete(AgentToken).where(AgentToken.expires_at <= now)),
        (
            "unanswered agent requests",
            delete(AgentRequest).where(
                AgentRequest.grant_id.is_(None), AgentRequest.expires_at <= now
            ),
        ),
        # A connection with no token left cannot come back to life.
        (
            "ended agent connections",
            delete(AgentGrant).where(
                AgentGrant.created_at < now - agent_access.UNUSED_CLIENT,
                ~exists().where(AgentToken.grant_id == AgentGrant.id),
            ),
        ),
    ]
    removed = {}
    for name, statement in steps:
        result = session.execute(statement.execution_options(synchronize_session=False))
        assert isinstance(result, CursorResult)
        removed[name] = result.rowcount
    removed["swap requests expired"] = swap_close.expire_started(session)
    removed["drafts of ended weeks"] = drafts.remove_ended(session)
    removed["unused agent clients"] = agent_access.remove_unused_clients(session)
    return removed


@jobs.handler(JOB)
def run(session: Session, payload: dict[str, Any]) -> None:
    removed = remove_old_data(session)
    logger.info("cleanup removed %s", {name: count for name, count in removed.items() if count})


def plan(session: Session) -> None:
    """Make sure the coming night's cleanup is queued. Safe to call again and again.

    Does not wake the worker: the worker itself calls this before it goes to sleep.
    """
    now = local_time.now().astimezone(local_time.LOCAL_ZONE)
    night = datetime.combine(now.date(), AT, tzinfo=local_time.LOCAL_ZONE)
    if night <= now:
        night = datetime.combine(now.date() + timedelta(days=1), AT, tzinfo=local_time.LOCAL_ZONE)
    row = insert(Job).values(
        kind=JOB, payload={}, run_at=night, key=f"{JOB}:{night.date().isoformat()}"
    )
    session.execute(row.on_conflict_do_nothing())
