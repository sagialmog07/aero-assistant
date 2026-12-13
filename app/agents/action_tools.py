"""What a connected agent can ask for that waits for its person's approval (D22).

A tool here only stores the request. The action runs when the person approves it in the
app, with their own login, which an agent does not have (`services/agent_actions.py`).
"""

from datetime import datetime

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app import local_time
from app.agents.tools import a_week, as_person
from app.services import agent_access, agent_actions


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


def register(server: MCPServer) -> None:
    @server.tool(
        annotations=ToolAnnotations(
            read_only_hint=False, destructive_hint=False, open_world_hint=False
        )
    )
    async def request_publish_week(week_start: str) -> Requested:
        """For general managers: ask to publish a week's roster. Nothing is published now:
        the person is told and approves or rejects it in the app. `week_start` is the Sunday,
        as YYYY-MM-DD.
        """
        week = a_week(week_start)

        def work(session: Session, _: object) -> Requested:
            action = agent_actions.request(
                session, _grant_id(), "publish_week", {"week_start": week.isoformat()}
            )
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
