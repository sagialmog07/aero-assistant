"""General managers read the security audit log and the record of logins. Nothing changes them."""

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.api.deps import DatabaseSession, ManagerLogin
from app.api.inputs import Limit
from app.services import audit, login_records
from app.services.login_records import Outcome

router = APIRouter(tags=["managers"])


class LogEntry(BaseModel):
    id: int
    at: datetime
    # Both empty when a command run on the server did it.
    actor_id: int | None
    actor_name: str | None
    action: str
    subject_type: str
    subject_id: int | None
    subject_name: str | None
    before: dict[str, Any] | None
    after: dict[str, Any] | None


class LogPage(BaseModel):
    entries: list[LogEntry]
    # Pass as `older_than_id` to get the next page. Empty on the last page.
    next_older_than_id: int | None


@router.get("/audit-log")
def read_audit_log(
    login: ManagerLogin,
    database: DatabaseSession,
    limit: Limit = 50,
    older_than_id: Annotated[int | None, Query(ge=1)] = None,
) -> LogPage:
    # One more than asked for shows whether another page exists.
    found = audit.entries(database, login.employee, limit=limit + 1, older_than_id=older_than_id)
    page = found[:limit]
    return LogPage(
        entries=[
            LogEntry(
                id=entry.id,
                at=entry.at,
                actor_id=entry.actor_id,
                actor_name=None if actor is None else f"{actor.first_name} {actor.last_name}",
                action=entry.action,
                subject_type=entry.subject_type,
                subject_id=entry.subject_id,
                subject_name=entry.subject_name,
                before=entry.before,
                after=entry.after,
            )
            for entry, actor in page
        ],
        next_older_than_id=page[-1][0].id if len(found) > limit else None,
    )


class LoginRecordEntry(BaseModel):
    id: int
    at: datetime
    # Empty when no such user exists (what was typed is not kept).
    username: str | None
    outcome: Outcome
    user_agent: str | None


class LoginRecordPage(BaseModel):
    entries: list[LoginRecordEntry]
    # Pass as `older_than_id` to get the next page. Empty on the last page.
    next_older_than_id: int | None


@router.get("/login-records")
def read_login_records(
    login: ManagerLogin,
    database: DatabaseSession,
    limit: Limit = 50,
    older_than_id: Annotated[int | None, Query(ge=1)] = None,
    username: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    outcome: Outcome | None = None,
) -> LoginRecordPage:
    found = login_records.records(
        database,
        login.employee,
        limit=limit + 1,
        older_than_id=older_than_id,
        username=username,
        outcome=outcome,
    )
    page = found[:limit]
    return LoginRecordPage(
        entries=[
            LoginRecordEntry(
                id=entry.id,
                at=entry.at,
                username=entry.username,
                outcome=Outcome(entry.outcome),
                user_agent=entry.user_agent,
            )
            for entry in page
        ],
        next_older_than_id=page[-1].id if len(found) > limit else None,
    )
