"""A general manager's planning, done through an agent (D22).

Each function calls the service the screen calls, as the person the connection acts for,
and writes that it was done through the agent. Nothing here removes anything: that waits
for the person's approval in the app. Functions flush but do not commit.
"""

from datetime import date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import local_time
from app.models import (
    AgentGrant,
    Employee,
    JobRole,
    PriorityKind,
    RosterSlot,
    ShiftDemand,
)
from app.services import agent_access, agent_week
from app.services.people.permissions import require_manager
from app.services.planning import drafts, priorities, scheduling, submissions
from app.services.planning.weeks import find_deadline
from app.services.rostering import assignments


class UnknownPositionError(Exception):
    """No such shift, position or person."""


def positions_of(
    session: Session, manager: Employee, shift_ids: list[int]
) -> tuple[dict[tuple[int, JobRole, int], int], dict[int, int]]:
    """The ids an agent needs to name a position, and each shift's tool."""
    require_manager(manager)
    slots = session.scalars(select(RosterSlot).where(RosterSlot.shift_demand_id.in_(shift_ids)))
    tools = session.execute(
        select(ShiftDemand.id, ShiftDemand.tool_id).where(ShiftDemand.id.in_(shift_ids))
    )
    return (
        {(slot.shift_demand_id, slot.job_role, slot.position): slot.id for slot in slots},
        {shift_id: tool_id for shift_id, tool_id in tools},
    )


def run_scheduler(session: Session, grant_id: int, week_start: date) -> scheduling.RunOutcome:
    """The connection is not locked here: a run can take a minute, and a block or a
    disconnection must not wait for it. Its own lock keeps two runs apart.
    """
    grant = session.get(AgentGrant, grant_id)
    if grant is None:
        raise agent_access.NotAllowedError
    person = agent_access.person_of(session, grant)
    outcome = scheduling.run_week(session, person, week_start)
    agent_week.record(
        session, person, grant.client.name, week_start, "scheduler_run", run_id=outcome.run.id
    )
    return outcome


def assign_person(session: Session, grant_id: int, slot_id: int, employee_id: int) -> None:
    """Only where the screen would not ask to confirm anything."""
    grant, person = agent_access.owner_of(session, grant_id)
    require_manager(person)
    slot = session.get(RosterSlot, slot_id)
    employee = session.get(Employee, employee_id)
    if slot is None or employee is None:
        raise UnknownPositionError
    row = assignments.assign(session, person, slot, employee)
    day = row.start_at.astimezone(local_time.LOCAL_ZONE).date()
    agent_week.record(
        session,
        person,
        grant.client.name,
        local_time.week_start_of(day),
        "person_assigned",
        employee_id,
        shift_id=row.shift_demand_id,
        slot_id=slot_id,
    )


def set_deadline(
    session: Session,
    grant_id: int,
    week_start: date,
    edit_deadline: datetime,
    version: int | None,
) -> None:
    grant, person = agent_access.owner_of(session, grant_id)
    require_manager(person)
    found = find_deadline(session, week_start)
    if version != (None if found is None else found.version):
        raise agent_week.StaleEntryError
    submissions.set_deadline(session, person, week_start, edit_deadline)
    agent_week.record(
        session,
        person,
        grant.client.name,
        week_start,
        "deadline_set",
        edit_deadline=edit_deadline.isoformat(),
    )


def add_priority(
    session: Session, grant_id: int, week_start: date, kind: PriorityKind, **fields: Any
) -> int:
    grant, person = agent_access.owner_of(session, grant_id)
    row = priorities.add(session, person, week_start, kind, **fields)
    agent_week.record(
        session, person, grant.client.name, week_start, "priority_added", priority_id=row.id
    )
    return row.id


def save_draft(
    session: Session, grant_id: int, week_start: date, name: str, note: str | None
) -> int:
    grant, person = agent_access.owner_of(session, grant_id)
    draft = drafts.save_roster(session, person, week_start, name, note)
    agent_week.record(
        session, person, grant.client.name, week_start, "draft_saved", draft_id=draft.id
    )
    return draft.id
