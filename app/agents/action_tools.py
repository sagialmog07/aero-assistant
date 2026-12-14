"""What a connected agent can ask for that waits for its person's approval (D22).

A tool here only stores the request. The action runs when the person approves it in the
app, with their own login, which an agent does not have (`services/agent_actions.py`).
"""

from datetime import datetime
from typing import Any

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app import local_time
from app.agents.tools import a_week, as_person
from app.services import agent_access, agent_actions
from app.services.agent_kind import ImpossibleError, NoSuchThingError


class Requested(BaseModel):
    # For `action_status`.
    action_id: int
    status: str
    # The person approves in the app before then, or nothing happens.
    expires_at: datetime


class ActionStatus(BaseModel):
    action_id: int
    # "pending", "approved", "rejected" or "expired".
    status: str


def _grant_id() -> int:
    token = get_access_token()
    # `as_person` refused the request already if there is no token.
    assert token is not None and token.subject is not None
    return int(token.subject)


async def _ask(kind: str, arguments: dict[str, Any]) -> Requested:
    """Store a request. The service refuses what the person may not do."""

    def work(session: Session, _: object) -> Requested:
        action = agent_actions.request(session, _grant_id(), kind, arguments)
        return Requested(
            action_id=action.id,
            status=action.status.value,
            expires_at=action.expires_at.astimezone(local_time.LOCAL_ZONE),
        )

    try:
        return await as_person(work)
    except agent_access.NotAllowedError:
        raise ToolError("This connection may not be used now.") from None
    except agent_actions.TooManyWaitingError:
        raise ToolError(
            "Too many requests are waiting. The person has to answer them in the app."
        ) from None
    except agent_actions.InvalidActionError:
        raise ToolError("These ids do not fit this action.") from None
    except NoSuchThingError:
        raise ToolError("There is no such thing to do this to.") from None
    except ImpossibleError:
        raise ToolError("This cannot be done as things are now.") from None


def register(server: MCPServer) -> None:
    waits = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False)

    @server.tool(annotations=waits)
    async def request_publish_week(week_start: str) -> Requested:
        """For general managers: ask to publish a week's roster. Nothing is published now:
        the person is told and approves or rejects it in the app. `week_start` is the Sunday,
        as YYYY-MM-DD.
        """
        return await _ask("publish_week", {"week_start": a_week(week_start).isoformat()})

    @server.tool(annotations=waits)
    async def request_remove_person(shift_id: int, slot_id: int, employee_id: int) -> Requested:
        """For general managers: ask to take a person off a position. Ids from `week_plan`.
        Like every `request_` tool, nothing happens until approved in the app.
        """
        return await _ask(
            "remove_person",
            {"shift_id": shift_id, "slot_id": slot_id, "employee_id": employee_id},
        )

    @server.tool(annotations=waits)
    async def request_share_lead(shift_id: int, slot_id: int, employee_id: int) -> Requested:
        """For general managers: ask to let the person who leads one shift of a two-tool
        mission also lead this position of the other. Ids from `week_plan`.
        """
        return await _ask(
            "share_lead", {"shift_id": shift_id, "slot_id": slot_id, "employee_id": employee_id}
        )

    @server.tool(annotations=waits)
    async def request_remove_priority(week_start: str, priority_id: int) -> Requested:
        """For general managers: ask to delete a weekly priority (`weekly_priorities`)."""
        return await _ask(
            "remove_priority",
            {"week_start": a_week(week_start).isoformat(), "priority_id": priority_id},
        )

    @server.tool(annotations=waits)
    async def request_apply_draft(week_start: str, draft_id: int) -> Requested:
        """For general managers: ask to make the week as a saved draft has it
        (`saved_drafts`). A draft with warnings is applied only on the drafts screen.
        """
        return await _ask(
            "apply_draft", {"week_start": a_week(week_start).isoformat(), "draft_id": draft_id}
        )

    @server.tool(annotations=waits)
    async def request_delete_draft(week_start: str, draft_id: int) -> Requested:
        """For general managers: ask to delete a saved draft (`saved_drafts`)."""
        return await _ask(
            "delete_draft", {"week_start": a_week(week_start).isoformat(), "draft_id": draft_id}
        )

    @server.tool(annotations=waits)
    async def request_approve_shortfall(week_start: str, employee_id: int) -> Requested:
        """For general managers: ask to accept one person being below their contract
        (`week_shortfalls`), which publishing needs.
        """
        return await _ask(
            "approve_shortfall",
            {"week_start": a_week(week_start).isoformat(), "employee_id": employee_id},
        )

    @server.tool(annotations=waits)
    async def request_remove_shortfall_approval(week_start: str, employee_id: int) -> Requested:
        """For general managers: ask to take back such an acceptance."""
        return await _ask(
            "remove_shortfall_approval",
            {"week_start": a_week(week_start).isoformat(), "employee_id": employee_id},
        )

    @server.tool(annotations=waits)
    async def request_delete_constraint(constraint_id: int) -> Requested:
        """Ask to delete a constraint (`my_week`; a general manager also `employee_week`)."""
        return await _ask("delete_constraint", {"entry_id": constraint_id})

    @server.tool(annotations=waits)
    async def request_delete_preferred_day(preference_id: int) -> Requested:
        """Ask to delete a preferred day (`my_week`; a general manager also `employee_week`)."""
        return await _ask("delete_preference", {"entry_id": preference_id})

    @server.tool(annotations=waits)
    async def request_cancel_shift(shift_id: int, hide: bool = False) -> Requested:
        """For general managers: ask to cancel a shift; with `hide`, also take it off the
        weekly plan.
        """
        return await _ask("cancel_shift", {"shift_id": shift_id, "hide": hide})

    @server.tool(annotations=waits)
    async def request_hide_shift(shift_id: int) -> Requested:
        """For general managers: ask to take a cancelled shift off the weekly plan."""
        return await _ask("hide_shift", {"shift_id": shift_id})

    @server.tool(annotations=waits)
    async def request_delete_shift(shift_id: int) -> Requested:
        """For general managers: ask to delete a shift nobody was ever on."""
        return await _ask("delete_shift", {"shift_id": shift_id})

    @server.tool(annotations=waits)
    async def request_unlink_shifts(mission_id: int) -> Requested:
        """For general managers: ask to split a two-tool mission (`shift_details`)."""
        return await _ask("unlink_shifts", {"mission_id": mission_id})

    @server.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
    async def action_status(action_id: int) -> ActionStatus:
        """What became of a request this connection made. Kept for a week after it expires."""
        if not 1 <= action_id < 2**31:
            raise ToolError("There is no such request.")

        def work(session: Session, _: object) -> ActionStatus:
            found = agent_actions.status_of(session, _grant_id(), action_id)
            return ActionStatus(action_id=action_id, status=found)

        try:
            return await as_person(work)
        except agent_actions.UnknownActionError:
            raise ToolError("There is no such request.") from None
