"""Rules for tools: what shifts fly with. Managers only.

Functions flush but do not commit: the caller decides.
"""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app import local_time
from app.models import Employee, Tool
from app.services import audit
from app.services.people.permissions import require_manager


class RetiredToolError(Exception):
    """A retired tool cannot be chosen for something new."""


@dataclass(frozen=True)
class Details:
    name: str
    color: str


def list_tools(session: Session, manager: Employee, *, retired: bool = False) -> list[Tool]:
    require_manager(manager)
    is_retired = Tool.retired_at.is_not(None) if retired else Tool.retired_at.is_(None)
    return list(session.scalars(select(Tool).where(is_retired).order_by(Tool.name, Tool.id)))


def create_tool(session: Session, manager: Employee, details: Details) -> Tool:
    require_manager(manager)
    tool = Tool(name=details.name.strip(), color=details.color.lower())
    session.add(tool)
    session.flush()
    _record(session, audit.Action.TOOL_CREATED, manager, tool, after=_values(tool))
    return tool


def update_tool(
    session: Session, manager: Employee, tool: Tool, details: Details, *, version: int
) -> None:
    require_manager(manager)
    _lock(session, tool, version)
    before = _values(tool)
    tool.name = details.name.strip()
    tool.color = details.color.lower()
    session.flush()
    if _values(tool) != before:
        _record(
            session, audit.Action.TOOL_CHANGED, manager, tool, before=before, after=_values(tool)
        )


def retire(session: Session, manager: Employee, tool: Tool, *, version: int) -> None:
    require_manager(manager)
    _lock(session, tool, version)
    if tool.retired_at is not None:
        return
    tool.retired_at = local_time.now()
    tool.retired_by_id = manager.id
    session.flush()
    _record(session, audit.Action.TOOL_RETIRED, manager, tool)


def restore(session: Session, manager: Employee, tool: Tool, *, version: int) -> None:
    require_manager(manager)
    _lock(session, tool, version)
    if tool.retired_at is None:
        return
    tool.retired_at = None
    tool.retired_by_id = None
    session.flush()
    _record(session, audit.Action.TOOL_RESTORED, manager, tool)


def require_in_use(session: Session, tool: Tool) -> None:
    """Refuse a retired tool, for a new choice of it.

    Read again under a shared lock: a retirement happening at this moment either finishes
    first and is seen here, or waits.
    """
    session.refresh(tool, with_for_update={"read": True})
    if tool.retired_at is not None:
        raise RetiredToolError


def _lock(session: Session, tool: Tool, version: int) -> None:
    session.refresh(tool, with_for_update={"key_share": True})
    if tool.version != version:
        raise StaleDataError("the tool was changed since it was read")


def _values(tool: Tool) -> dict[str, object]:
    return {"name": tool.name, "color": tool.color}


def _record(
    session: Session,
    action: audit.Action,
    manager: Employee,
    tool: Tool,
    *,
    before: dict[str, object] | None = None,
    after: dict[str, object] | None = None,
) -> None:
    audit.record(
        session,
        action,
        manager,
        audit.Subject.TOOL,
        subject_id=tool.id,
        subject_name=tool.name,
        before=before,
        after=after,
    )
