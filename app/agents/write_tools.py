"""What a connected agent can change in a week's entries: its person's own, and for a
general manager anyone's (`employee_id`).

Each tool checks its input with the same models the screens use, then calls
`services/agent_week.py`, which writes the audit log. Nothing here sends a week or
deletes anything: sending vouches for the entries, and deleting waits for the person's
approval in the app (D22).
"""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Annotated, Any

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.agents.tools import a_week, as_person
from app.services import agent_access, agent_week
from app.services.planning import constraints, submissions
from app.services.planning.week_inputs import ConstraintFields, DesiredShifts, PreferenceFields
from app.services.planning.weeks import DeadlinePassedError, WeekNotOpenError

# Leave out for the user's own week. Naming somebody else is for general managers.
Person = Annotated[int | None, Field(ge=1, le=2**31 - 1)]


class Saved(BaseModel):
    # Pass both back to change the entry again.
    id: int
    version: int


def checked[Fields: BaseModel](model: type[Fields], **values: Any) -> Fields:
    try:
        return model.model_validate(values)
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(map(str, e['loc'])) or 'input'}: {e['msg']}" for e in error.errors()
        )
        raise ToolError(problems) from None


@contextmanager
def refusals() -> Iterator[None]:
    """Each refusal in words the agent can act on. The transaction is rolled back."""
    try:
        yield
    except agent_access.NotAllowedError:
        raise ToolError("This connection may not be used now.") from None
    except agent_week.UnknownPersonError:
        raise ToolError("There is no such person.") from None
    except agent_week.UnknownEntryError:
        raise ToolError("There is no such entry.") from None
    except constraints.ReplacedEntryError:
        raise ToolError("There is no such entry.") from None
    except (agent_week.StaleEntryError, StaleDataError):
        raise ToolError("This changed since you read it. Call `my_week` again.") from None
    except DeadlinePassedError:
        raise ToolError("The deadline for this week has passed.") from None
    except WeekNotOpenError:
        raise ToolError("This week is not open for changes.") from None
    except constraints.TooManyConstraintsError:
        raise ToolError("This week already has the most constraints it may hold.") from None
    except submissions.TooManyShiftsError:
        raise ToolError("That number of shifts is not allowed.") from None
    except IntegrityError as error:
        if "day_preference" in str(error.orig):
            raise ToolError("That day is already a preferred day.") from None
        if "uq_weekly_submission" in str(error.orig):
            raise ToolError("This changed since you read it. Call `my_week` again.") from None
        raise


async def write[T](change: Callable[[Session, int], T]) -> T:
    token = get_access_token()

    def work(session: Session, _: object) -> T:
        # `as_person` refused the request already if there is no token.
        assert token is not None and token.subject is not None
        return change(session, int(token.subject))

    with refusals():
        return await as_person(work)


def register(server: MCPServer) -> None:
    adds = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False)
    changes = ToolAnnotations(read_only_hint=False, destructive_hint=True, open_world_hint=False)

    @server.tool(annotations=adds)
    async def add_constraint(
        start_at: str,
        end_at: str,
        reason: str,
        details: str | None = None,
        employee_id: Person = None,
    ) -> Saved:
        """Add a time the user cannot work. `start_at` and `end_at` are ISO 8601 with a time
        zone offset. `reason` is a word or two. The week still has to be sent in the app.
        """
        fields = checked(
            ConstraintFields,
            start_at=start_at,
            end_at=end_at,
            reason=reason,
            details=details or None,
        )

        def change(session: Session, grant_id: int) -> Saved:
            row = agent_week.add_constraint(
                session, grant_id, employee_id=employee_id, **fields.model_dump()
            )
            return Saved(id=row.id, version=row.version)

        return await write(change)

    @server.tool(annotations=changes)
    async def change_constraint(
        constraint_id: int,
        version: int,
        start_at: str,
        end_at: str,
        reason: str,
        details: str | None = None,
        employee_id: Person = None,
    ) -> Saved:
        """Replace one of the user's constraints. Take `constraint_id` and `version` from
        `my_week`, and send every field: what is left out is cleared. The answer may carry
        a new id.
        """
        if not 1 <= constraint_id < 2**31:
            raise ToolError("There is no such entry.")
        fields = checked(
            ConstraintFields,
            start_at=start_at,
            end_at=end_at,
            reason=reason,
            details=details or None,
        )

        def change(session: Session, grant_id: int) -> Saved:
            row = agent_week.change_constraint(
                session,
                grant_id,
                constraint_id,
                version,
                employee_id=employee_id,
                **fields.model_dump(),
            )
            return Saved(id=row.id, version=row.version)

        return await write(change)

    @server.tool(annotations=adds)
    async def add_preferred_day(
        day: str, note: str | None = None, employee_id: Person = None
    ) -> Saved:
        """Add a day the user would like to work, as YYYY-MM-DD. The week still has to be
        sent in the app.
        """
        fields = checked(PreferenceFields, day=day, note=note or None)

        def change(session: Session, grant_id: int) -> Saved:
            row = agent_week.add_preference(
                session, grant_id, fields.day, fields.note or None, employee_id=employee_id
            )
            return Saved(id=row.id, version=row.version)

        return await write(change)

    @server.tool(annotations=changes)
    async def change_preferred_day(
        preference_id: int,
        version: int,
        day: str,
        note: str | None = None,
        employee_id: Person = None,
    ) -> Saved:
        """Replace one of the user's preferred days. Take `preference_id` and `version` from
        `my_week`; a note that is left out is cleared. The answer may carry a new id.
        """
        if not 1 <= preference_id < 2**31:
            raise ToolError("There is no such entry.")
        fields = checked(PreferenceFields, day=day, note=note or None)

        def change(session: Session, grant_id: int) -> Saved:
            row = agent_week.change_preference(
                session,
                grant_id,
                preference_id,
                version,
                fields.day,
                fields.note or None,
                employee_id=employee_id,
            )
            return Saved(id=row.id, version=row.version)

        return await write(change)

    @server.tool(annotations=changes)
    async def set_desired_shifts(
        week_start: str, count: int, version: int | None = None, employee_id: Person = None
    ) -> None:
        """Set how many shifts the user asks for in a week. `week_start` is the Sunday, as
        YYYY-MM-DD. `version` is `submission_version` from `my_week`, left out if it was
        null.
        """
        week = a_week(week_start)
        fields = checked(DesiredShifts, count=count, version=version)

        def change(session: Session, grant_id: int) -> None:
            agent_week.set_desired_shifts(
                session, grant_id, week, fields.count, fields.version, employee_id=employee_id
            )

        await write(change)
