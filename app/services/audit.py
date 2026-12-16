"""The security audit log (D9).

`record` only adds the entry to the caller's transaction. The action and its entry are
therefore saved together or not at all.
"""

from enum import StrEnum
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditEntry, Employee
from app.services.people.permissions import require_manager


class Action(StrEnum):
    SIGNUP_APPROVED = "signup_approved"
    SIGNUP_REJECTED = "signup_rejected"
    FIRST_MANAGER_CREATED = "first_manager_created"
    PASSWORD_RESET = "password_reset"
    USER_BLOCKED = "user_blocked"
    USER_UNBLOCKED = "user_unblocked"
    USER_DEACTIVATED = "user_deactivated"
    USER_REACTIVATED = "user_reactivated"
    LOGIN_UNLOCKED = "login_unlocked"
    SIGNUP_PLACES_OPENED = "signup_places_opened"
    KM_APPROVED = "km_approved"
    KM_REJECTED = "km_rejected"
    ABSENCE_APPROVED = "absence_approved"
    ABSENCE_REJECTED = "absence_rejected"
    ABSENCE_CANCELLED = "absence_cancelled"
    DEADLINE_SET = "deadline_set"
    SHIFT_CANCELLED = "shift_cancelled"
    SHIFT_HIDDEN = "shift_hidden"
    SHIFT_DRAFT_CONFIRMED = "shift_draft_confirmed"
    SHIFT_DRAFT_REMOVED = "shift_draft_removed"
    SHORT_BREAK_APPROVED = "short_break_approved"
    SWAP_APPROVED = "swap_approved"
    PERMISSION_CHANGED = "permission_changed"
    CERTIFICATIONS_CHANGED = "certifications_changed"
    VEHICLE_RETIRED = "vehicle_retired"
    OFFICE_DUTY_CREATED = "office_duty_created"
    OFFICE_DUTY_CHANGED = "office_duty_changed"
    OFFICE_DUTY_DELETED = "office_duty_deleted"
    OFFICE_ASSIGNED = "office_assigned"
    OFFICE_REMOVED = "office_removed"
    AIRCRAFT_CREATED = "aircraft_created"
    AIRCRAFT_CHANGED = "aircraft_changed"
    AIRCRAFT_RETIRED = "aircraft_retired"
    AIRCRAFT_RESTORED = "aircraft_restored"
    AIRCRAFT_SERVICEABLE = "aircraft_serviceable"
    VEHICLE_RESTORED = "vehicle_restored"
    SITE_CREATED = "site_created"
    SITE_CHANGED = "site_changed"
    SITE_RETIRED = "site_retired"
    SITE_RESTORED = "site_restored"
    TOOL_CREATED = "tool_created"
    TOOL_CHANGED = "tool_changed"
    TOOL_RETIRED = "tool_retired"
    TOOL_RESTORED = "tool_restored"
    SCHEDULE_RUN = "schedule_run"
    ROSTER_PUBLISHED = "roster_published"
    ROSTER_ASSIGNED = "roster_assigned"
    ROSTER_REMOVED = "roster_removed"
    ROSTER_LEAD_SHARED = "roster_lead_shared"
    ROSTER_LODGING_CHANGED = "roster_lodging_changed"
    SHORTFALL_APPROVED = "shortfall_approved"
    SHORTFALL_APPROVAL_REMOVED = "shortfall_approval_removed"
    DRAFT_APPLIED = "draft_applied"
    AGENT_CONNECTED = "agent_connected"
    AGENT_DISCONNECTED = "agent_disconnected"
    AGENT_ACTION_REQUESTED = "agent_action_requested"
    AGENT_ACTION_APPROVED = "agent_action_approved"
    AGENT_ACTION_REJECTED = "agent_action_rejected"
    AGENT_WEEK_CHANGED = "agent_week_changed"
    AGENT_CHANGE = "agent_change"


class Subject(StrEnum):
    ACCOUNT = "account"
    LOGIN = "login"  # a username, which may or may not belong to an account
    SIGNUP_DAY = "signup_day"
    KM_UPDATE = "km_update"
    ABSENCE = "absence"
    WEEK = "week"
    SHIFT = "shift"
    VEHICLE = "vehicle"
    SITE = "site"
    TOOL = "tool"
    AIRCRAFT = "aircraft"
    OFFICE = "office"
    ROSTER = "roster"
    AGENT_ACTION = "agent_action"
    RECORD = "record"


def record(
    session: Session,
    action: Action,
    actor: Employee | None,
    subject: Subject,
    *,
    subject_id: int | None = None,
    subject_name: str | None = None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
) -> None:
    """`actor` is None only for a command run on the server."""
    session.add(
        AuditEntry(
            action=action,
            actor_id=None if actor is None else actor.id,
            subject_type=subject,
            subject_id=subject_id,
            subject_name=subject_name,
            before=before,
            after=after,
        )
    )


def entries(
    session: Session, manager: Employee, *, limit: int, older_than_id: int | None = None
) -> list[tuple[AuditEntry, Employee | None]]:
    """Newest first, each with the employee who acted."""
    require_manager(manager)
    query = (
        select(AuditEntry, Employee)
        .outerjoin(Employee, AuditEntry.actor_id == Employee.id)
        .order_by(AuditEntry.id.desc())
        .limit(limit)
    )
    if older_than_id is not None:
        query = query.where(AuditEntry.id < older_than_id)
    return [(entry, actor) for entry, actor in session.execute(query)]
