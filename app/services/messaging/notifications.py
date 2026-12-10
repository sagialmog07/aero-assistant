"""The in-app inbox. A message is a kind and values; the screens write the Hebrew sentence.

Never put a constraint's or absence's reason, or other private text, in the values (D9).
Functions flush but do not commit.
"""

from collections.abc import Iterable
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app import local_time
from app.models import Employee, Notification, PermissionRole
from app.services import jobs
from app.services.messaging import push


def notify(
    session: Session, employee_ids: Iterable[int], kind: str, params: dict[str, Any]
) -> None:
    people = sorted(set(employee_ids))
    for employee_id in people:
        session.add(Notification(employee_id=employee_id, kind=kind, params=params))
    session.flush()
    if people and push.enabled():
        # Sent by a job, so only if this change is saved, and without making it wait.
        jobs.enqueue(session, push.JOB, {"employee_ids": people}, local_time.now())


def manager_ids(session: Session) -> list[int]:
    """The general managers who have not left."""
    query = select(Employee.id).where(
        Employee.permission_role == PermissionRole.MANAGER, Employee.deactivated_at.is_(None)
    )
    return list(session.scalars(query))


def inbox(
    session: Session, employee: Employee, *, limit: int, older_than_id: int | None
) -> list[Notification]:
    """The person's own messages, newest first."""
    query = (
        select(Notification)
        .where(Notification.employee_id == employee.id)
        .order_by(Notification.id.desc())
        .limit(limit)
    )
    if older_than_id is not None:
        query = query.where(Notification.id < older_than_id)
    return list(session.scalars(query))


def unread_count(session: Session, employee: Employee) -> int:
    query = select(func.count()).where(
        Notification.employee_id == employee.id, Notification.read_at.is_(None)
    )
    return session.scalar(query) or 0


def mark_read(session: Session, employee: Employee, up_to_id: int) -> None:
    """Mark the person's own messages up to this one as read. Newer ones stay unread."""
    session.execute(
        update(Notification)
        .where(
            Notification.employee_id == employee.id,
            Notification.id <= up_to_id,
            Notification.read_at.is_(None),
        )
        .values(read_at=local_time.now())
    )
