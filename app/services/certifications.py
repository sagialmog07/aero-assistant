"""Who may fly which tool, in which job role.

Functions flush nothing: they change the employee in memory, and the caller saves.
"""

from collections.abc import Collection, Iterable
from dataclasses import dataclass
from typing import NamedTuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Certification, Employee, JobRole, Platform, Tool


class InvalidCertificationError(Exception):
    """An unknown tool, or a job role the person does not hold."""


class RetiredToolError(Exception):
    """Nobody new is certified for a tool that is no longer used."""


class Grant(NamedTuple):
    tool_id: int
    job_role: JobRole


@dataclass(frozen=True)
class Proposed:
    """A person as a change would leave them, for the qualification rules."""

    is_operator: bool
    is_technician: bool
    is_shift_manager: bool
    is_technical_lead: bool
    operator_2c: bool
    operator_3b: bool
    technician_2c: bool
    technician_3b: bool


def grants_of(employee: Employee) -> set[Grant]:
    return {Grant(c.tool_id, c.job_role) for c in employee.certifications}


def rows_for(
    session: Session,
    wanted: Iterable[Grant],
    *,
    is_operator: bool,
    is_technician: bool,
    current: Collection[Certification] = (),
) -> list[Certification]:
    """The rows for `wanted`, keeping the ones in `current` that stay.

    A certification the person already has may stay after its tool is retired.
    """
    held = {Grant(c.tool_id, c.job_role): c for c in current}
    roles = {JobRole.OPERATOR: is_operator, JobRole.TECHNICIAN: is_technician}
    result = []
    for grant in sorted(set(wanted)):
        if not roles[grant.job_role]:
            raise InvalidCertificationError("a certification needs its job role")
        row = held.get(grant)
        if row is None:
            tool = session.get(Tool, grant.tool_id)
            if tool is None:
                raise InvalidCertificationError("no such tool")
            if tool.retired_at is not None:
                raise RetiredToolError
            row = Certification(tool=tool, tool_id=tool.id, job_role=grant.job_role)
        result.append(row)
    return result


def proposed(
    rows: Collection[Certification],
    *,
    is_operator: bool,
    is_technician: bool,
    is_shift_manager: bool,
    is_technical_lead: bool,
) -> Proposed:
    flown = {(c.job_role, c.tool.legacy_platform) for c in rows}
    return Proposed(
        is_operator=is_operator,
        is_technician=is_technician,
        is_shift_manager=is_shift_manager,
        is_technical_lead=is_technical_lead,
        operator_2c=(JobRole.OPERATOR, Platform.P2C) in flown,
        operator_3b=(JobRole.OPERATOR, Platform.P3B) in flown,
        technician_2c=(JobRole.TECHNICIAN, Platform.P2C) in flown,
        technician_3b=(JobRole.TECHNICIAN, Platform.P3B) in flown,
    )


def described(session: Session, grants: Collection[Grant]) -> list[str]:
    """For the audit log, in words: "operator 2C"."""
    if not grants:
        return []
    ids = {grant.tool_id for grant in grants}
    found = session.scalars(select(Tool).where(Tool.id.in_(ids)))
    names = {tool.id: tool.name for tool in found}
    return sorted(f"{grant.job_role.value} {names[grant.tool_id]}" for grant in grants)
