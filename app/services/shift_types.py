"""Shift types: saved requirements such as "netz" that fill in a new shift. Managers only.

A type is a template. A shift made from it copies its values, so changing or deleting a
type never changes shifts that already exist (see `models/shift_type.py`).
Functions flush but do not commit.
"""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Employee, ShiftType, Tool
from app.services import tools
from app.services.people.permissions import require_manager


class NameTakenError(Exception):
    """Another type already has this name, ignoring upper and lower case."""


def _require_free_name(session: Session, name: str, except_id: int | None = None) -> None:
    # Checked first for a clear error; the unique index still decides in a race.
    query = select(ShiftType.id).where(func.lower(ShiftType.name) == name.strip().lower())
    if except_id is not None:
        query = query.where(ShiftType.id != except_id)
    if session.scalars(query).first() is not None:
        raise NameTakenError


def list_types(session: Session, manager: Employee) -> list[ShiftType]:
    require_manager(manager)
    return list(session.scalars(select(ShiftType).order_by(func.lower(ShiftType.name))))


def create_type(
    session: Session,
    manager: Employee,
    *,
    name: str,
    tool: Tool,
    operators_required: int,
    technicians_required: int,
) -> ShiftType:
    require_manager(manager)
    _require_free_name(session, name)
    tools.require_in_use(session, tool)
    shift_type = ShiftType(
        name=name.strip(),
        tool=tool,
        operators_required=operators_required,
        technicians_required=technicians_required,
    )
    session.add(shift_type)
    session.flush()
    return shift_type


def update_type(
    session: Session,
    manager: Employee,
    shift_type: ShiftType,
    *,
    name: str,
    tool: Tool,
    operators_required: int,
    technicians_required: int,
) -> None:
    """Change the template. Shifts already made from it keep their own values."""
    require_manager(manager)
    _require_free_name(session, name, except_id=shift_type.id)
    shift_type.name = name.strip()
    # A retired tool the type already has may stay.
    if tool.id != shift_type.tool_id:
        tools.require_in_use(session, tool)
    shift_type.tool = tool
    shift_type.operators_required = operators_required
    shift_type.technicians_required = technicians_required
    session.flush()


def delete_type(session: Session, manager: Employee, shift_type: ShiftType) -> None:
    """Shifts made from it stay, and only lose the note of which type filled them in."""
    require_manager(manager)
    session.delete(shift_type)
    session.flush()
