"""A general manager's planning through a connected agent. A worker's agent is refused by
the services. Nothing here removes or publishes anything: that waits for approval.
"""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Annotated

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agents.tools import a_week
from app.agents.write_tools import checked, write
from app.models import DRAFT_NAME_LENGTH, DRAFT_NOTE_LENGTH, MAX_CERTIFIED_COUNT, PriorityKind
from app.services import agent_planning
from app.services import tools as tool_rules
from app.services.inputs import Day, Moment
from app.services.planning import drafts, priorities, scheduling
from app.services.planning.week_inputs import Strict
from app.services.rostering import assignments

Id = Annotated[int, Field(ge=1, le=2**31 - 1)]


class _Deadline(Strict):
    edit_deadline: Moment


class _Day(Strict):
    day: Day | None


class _Draft(Strict):
    name: str = Field(min_length=1, max_length=DRAFT_NAME_LENGTH)
    note: str | None = Field(default=None, max_length=DRAFT_NOTE_LENGTH)


class Run(BaseModel):
    filled: int
    # Positions left empty. `week_plan` shows which.
    missing: int
    # True: it could not prove in time that no more positions could be filled.
    timed_out: bool
    not_submitted: list[str]


class Added(BaseModel):
    id: int


_WORDS: dict[type[Exception], str] = {
    agent_planning.UnknownPositionError: "There is no such position or person.",
    scheduling.SchedulerBusyError: "A run is in progress. Try again shortly.",
    scheduling.RosterChangedError: "The roster changed meanwhile. Read `week_plan` again.",
    assignments.UnavailableError: (
        "That person has a constraint or an absence then. A manager confirms that in the app."
    ),
    assignments.ShortBreakError: (
        "That person would have less than 12 hours of rest. A manager confirms that in the app."
    ),
    assignments.CancelledShiftError: "The shift was cancelled.",
    assignments.DeactivatedError: "That person left the department.",
    assignments.NotQualifiedError: "That person may not fill this position.",
    assignments.OverlapError: "That person is already on a shift then.",
    assignments.SlotTakenError: "Someone is already on this position.",
    priorities.EmployeeNotSchedulableError: "That person cannot be scheduled.",
    priorities.ShiftNotInWeekError: "That shift is not in the week.",
    priorities.UnknownToolError: "There is no such tool.",
    tool_rules.RetiredToolError: "That tool is retired.",
    priorities.DayNotInWeekError: "That day is not in the week.",
    priorities.TooManyPrioritiesError: "This week already has the most priorities it may hold.",
    priorities.DuplicatePriorityError: "That priority is already there.",
    drafts.WeekOverError: "That week has ended.",
    drafts.TooManyDraftsError: "This week already has the most drafts it may hold.",
    drafts.NameTakenError: "The week already has a draft with this name.",
}


@contextmanager
def _refusals() -> Iterator[None]:
    try:
        yield
    except priorities.PriorityFieldsError as error:
        raise ToolError(str(error)) from None
    except tuple(_WORDS) as error:
        raise ToolError(_WORDS[type(error)]) from None


async def _manage[T](change: Callable[[Session, int], T]) -> T:
    with _refusals():
        return await write(change)


def register(server: MCPServer) -> None:
    adds = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False)
    changes = ToolAnnotations(read_only_hint=False, destructive_hint=True, open_world_hint=False)

    @server.tool(annotations=adds)
    async def run_scheduler(week_start: str) -> Run:
        """For general managers: fill a week's empty positions. Positions already filled
        stay as they are. It may take a minute. `week_start` is the Sunday, as YYYY-MM-DD.
        """
        week = a_week(week_start)

        def change(session: Session, grant_id: int) -> Run:
            outcome = agent_planning.run_scheduler(session, grant_id, week)
            return Run(
                filled=outcome.run.filled_count,
                missing=len(outcome.run.missing),
                timed_out=outcome.run.timed_out,
                not_submitted=[f"{p.first_name} {p.last_name}" for p in outcome.not_submitted],
            )

        return await _manage(change)

    @server.tool(annotations=adds)
    async def assign_person(slot_id: Id, employee_id: Id) -> None:
        """For general managers: put a person on an empty position. `slot_id` is from
        `week_plan`. Refused when the app would ask to confirm something.
        """
        await _manage(
            lambda session, grant_id: agent_planning.assign_person(
                session, grant_id, slot_id, employee_id
            )
        )

    @server.tool(annotations=changes)
    async def set_deadline(week_start: str, edit_deadline: str, version: int | None = None) -> None:
        """For general managers: set or move the time until which workers may change a
        week. `edit_deadline` is ISO 8601 with a time zone offset. `version` is
        `deadline_version` from `week_status`, left out if it was null.
        """
        week = a_week(week_start)
        moment = checked(_Deadline, edit_deadline=edit_deadline).edit_deadline
        await _manage(
            lambda session, grant_id: agent_planning.set_deadline(
                session, grant_id, week, moment, version
            )
        )

    @server.tool(annotations=adds)
    async def add_priority(
        week_start: str,
        kind: PriorityKind,
        employee_id: Id | None = None,
        shift_id: Id | None = None,
        day: str | None = None,
        certification_tool_id: Id | None = None,
        count: Annotated[int | None, Field(ge=1, le=MAX_CERTIFIED_COUNT)] = None,
    ) -> Added:
        """For general managers: add a weekly priority. Fields by `kind`:
        `person_on_shift` takes employee_id and shift_id; `person_not_on_day` takes
        employee_id and day; `certified_on_shift` takes shift_id, certification_tool_id and
        count; `not_days_in_a_row` takes employee_id.
        """
        week = a_week(week_start)
        wanted = checked(_Day, day=day).day

        def change(session: Session, grant_id: int) -> Added:
            return Added(
                id=agent_planning.add_priority(
                    session,
                    grant_id,
                    week,
                    kind,
                    employee_id=employee_id,
                    shift_id=shift_id,
                    day=wanted,
                    certification_tool_id=certification_tool_id,
                    count=count,
                )
            )

        return await _manage(change)

    @server.tool(annotations=adds)
    async def save_draft(week_start: str, draft_name: str, note: str | None = None) -> Added:
        """For general managers: save the week's roster as it is now under a name."""
        week = a_week(week_start)
        fields = checked(_Draft, name=draft_name, note=note or None)

        def change(session: Session, grant_id: int) -> Added:
            return Added(
                id=agent_planning.save_draft(
                    session, grant_id, week, fields.name, fields.note or None
                )
            )

        return await _manage(change)
