"""A change made through an agent outside the week's entries (D22): one place that locks the
connection, runs the service as its person, and writes the audit row.

Functions flush but do not commit.
"""

from collections.abc import Callable

from sqlalchemy.orm import Session

from app.models import Employee
from app.services import agent_access, audit
from app.services.people.permissions import require_manager


def act(
    session: Session,
    grant_id: int,
    change: str,
    work: Callable[[Employee], int | None],
    *,
    managers_only: bool = True,
) -> int | None:
    """`work` calls a service and returns the id of what it changed. With `managers_only`
    the permission is asked before anything is looked up, so that a worker's agent learns
    nothing about which ids exist.
    """
    grant, person = agent_access.owner_of(session, grant_id)
    if managers_only:
        require_manager(person)
    changed = work(person)
    audit.record(
        session,
        audit.Action.AGENT_CHANGE,
        person,
        audit.Subject.RECORD,
        subject_id=changed,
        after={"agent": grant.client.name, "change": change},
    )
    session.flush()
    return changed
