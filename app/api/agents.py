"""The approval screen for a new agent, and the list of connected ones (D22). Every user,
for their own account only. The OAuth and MCP addresses themselves are in `app/agents`.

The secret naming a request travels in the body, never in the address, which is logged.
"""

from datetime import datetime

from fastapi import APIRouter, status
from mcp.server.auth.provider import construct_redirect_uri
from pydantic import BaseModel, ConfigDict, Field

from app import local_time
from app.api.deps import DatabaseSession, ReadyLogin
from app.api.errors import ApiError
from app.services import agent_access

router = APIRouter(prefix="/agents", tags=["agents"])


class RequestName(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request: str = Field(min_length=1, max_length=100)


class AskingAgent(BaseModel):
    # What the agent calls itself: nobody checked it.
    name: str
    # Where the answer goes. This cannot be faked, so the screen shows it.
    address: str


class Answer(BaseModel):
    # Where the browser goes next, back to the agent.
    redirect_to: str


class ConnectedAgent(BaseModel):
    id: int
    name: str
    address: str
    connected_at: datetime
    last_used_at: datetime | None


def _gone() -> ApiError:
    return ApiError(status.HTTP_404_NOT_FOUND, "agent_request_gone")


@router.post("/requests/read")
def read_request(body: RequestName, login: ReadyLogin, database: DatabaseSession) -> AskingAgent:
    try:
        found = agent_access.pending_request(database, body.request)
    except agent_access.UnknownRequestError:
        raise _gone() from None
    return AskingAgent(name=found.client.name, address=agent_access.host_of(found.redirect_uri))


@router.post("/requests/approve")
def approve_request(body: RequestName, login: ReadyLogin, database: DatabaseSession) -> Answer:
    try:
        request, code = agent_access.approve(database, login.account, login.employee, body.request)
    except agent_access.UnknownRequestError:
        raise _gone() from None
    answer = Answer(
        redirect_to=construct_redirect_uri(request.redirect_uri, code=code, state=request.state)
    )
    database.commit()
    return answer


@router.post("/requests/deny")
def deny_request(body: RequestName, login: ReadyLogin, database: DatabaseSession) -> Answer:
    try:
        request = agent_access.deny(database, body.request)
    except agent_access.UnknownRequestError:
        raise _gone() from None
    answer = Answer(
        redirect_to=construct_redirect_uri(
            request.redirect_uri, error="access_denied", state=request.state
        )
    )
    database.commit()
    return answer


@router.get("")
def my_agents(login: ReadyLogin, database: DatabaseSession) -> list[ConnectedAgent]:
    """The caller's connected agents, newest first."""

    def local(moment: datetime) -> datetime:
        return moment.astimezone(local_time.LOCAL_ZONE)

    return [
        ConnectedAgent(
            id=grant.id,
            name=grant.client.name,
            address=address,
            connected_at=local(grant.created_at),
            last_used_at=None if grant.last_used_at is None else local(grant.last_used_at),
        )
        for grant, address in agent_access.own_grants(database, login.account.id)
    ]


@router.post("/{agent_id}/disconnect", status_code=status.HTTP_204_NO_CONTENT)
def disconnect_agent(agent_id: int, login: ReadyLogin, database: DatabaseSession) -> None:
    try:
        agent_access.disconnect(database, login.employee, login.account.id, agent_id)
    except agent_access.UnknownGrantError:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found") from None
    database.commit()
