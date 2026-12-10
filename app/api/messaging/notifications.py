"""A person's own inbox."""

from datetime import datetime
from typing import Any

from fastapi import APIRouter, status
from pydantic import BaseModel, Field

from app import local_time
from app.api.deps import DatabaseSession, ReadyLogin
from app.api.inputs import AfterId, Limit
from app.services.messaging import notifications

router = APIRouter(tags=["notifications"])


class NotificationOut(BaseModel):
    id: int
    kind: str
    params: dict[str, Any]
    created_at: datetime
    read: bool


class InboxPage(BaseModel):
    notifications: list[NotificationOut]
    unread: int
    next_older_than_id: int | None


class ReadUpTo(BaseModel):
    up_to_id: int = Field(ge=1, le=2**62)


@router.get("/me/notifications")
def my_notifications(
    login: ReadyLogin,
    database: DatabaseSession,
    limit: Limit = 30,
    older_than_id: AfterId = None,
) -> InboxPage:
    """The caller's own messages, newest first."""
    found = notifications.inbox(
        database, login.employee, limit=limit + 1, older_than_id=older_than_id
    )
    page = [
        NotificationOut(
            id=row.id,
            kind=row.kind,
            params=row.params,
            created_at=row.created_at.astimezone(local_time.LOCAL_ZONE),
            read=row.read_at is not None,
        )
        for row in found[:limit]
    ]
    return InboxPage(
        notifications=page,
        unread=notifications.unread_count(database, login.employee),
        next_older_than_id=page[-1].id if len(found) > limit else None,
    )


@router.post("/me/notifications/read", status_code=status.HTTP_204_NO_CONTENT)
def read_my_notifications(body: ReadUpTo, login: ReadyLogin, database: DatabaseSession) -> None:
    notifications.mark_read(database, login.employee, body.up_to_id)
    database.commit()
