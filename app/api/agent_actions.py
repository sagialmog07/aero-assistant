"""What a person's agents asked to do and waits for their approval (D22). Every user, for
their own account only. Answered here, with the app's login: agents cannot reach these.
"""

from datetime import datetime

from fastapi import APIRouter, status
from pydantic import BaseModel, ConfigDict, Field

from app import local_time
from app.api.deps import DatabaseSession, ReadyLogin
from app.api.errors import ApiError
from app.services import agent_actions
from app.services.planning import shortfalls

router = APIRouter(prefix="/agent-actions", tags=["agents"])


class WaitingAction(BaseModel):
    id: int
    # What the agent calls itself: nobody checked it. The address cannot be faked.
    agent: str
    address: str
    # Written by the server from its own data. Empty when the person may not do it any more.
    title: str | None
    lines: list[str]
    # Send back when approving.
    fingerprint: str | None
    requested_at: datetime
    expires_at: datetime


class Approval(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fingerprint: str = Field(pattern="^[0-9a-f]{64}$")


def _gone() -> ApiError:
    return ApiError(status.HTTP_404_NOT_FOUND, "not_found")


@router.get("")
def waiting_actions(login: ReadyLogin, database: DatabaseSession) -> list[WaitingAction]:
    """The caller's waiting actions, oldest first: never more than 20."""
    return [
        WaitingAction(
            id=found.action.id,
            agent=found.agent,
            address=found.address,
            title=None if found.description is None else found.description.title,
            lines=[] if found.description is None else list(found.description.lines),
            fingerprint=None if found.description is None else found.description.fingerprint,
            requested_at=found.action.created_at.astimezone(local_time.LOCAL_ZONE),
            expires_at=found.action.expires_at.astimezone(local_time.LOCAL_ZONE),
        )
        for found in agent_actions.waiting(database, login.account.id, login.employee)
    ]


@router.post("/{action_id}/approve", status_code=status.HTTP_204_NO_CONTENT)
def approve_action(
    action_id: int, body: Approval, login: ReadyLogin, database: DatabaseSession
) -> None:
    try:
        agent_actions.approve(
            database, login.account.id, login.employee, action_id, body.fingerprint
        )
    except agent_actions.UnknownActionError:
        raise _gone() from None
    except agent_actions.ActionChangedError:
        raise ApiError(status.HTTP_409_CONFLICT, "agent_action_changed") from None
    except agent_actions.InvalidActionError:
        raise ApiError(status.HTTP_409_CONFLICT, "agent_action_impossible") from None
    except shortfalls.ShortfallsNotApprovedError as error:
        raise ApiError(
            status.HTTP_409_CONFLICT, "shortfalls_not_approved", {"waiting": error.waiting}
        ) from None
    database.commit()


@router.post("/{action_id}/reject", status_code=status.HTTP_204_NO_CONTENT)
def reject_action(action_id: int, login: ReadyLogin, database: DatabaseSession) -> None:
    try:
        agent_actions.reject(database, login.account.id, login.employee, action_id)
    except agent_actions.UnknownActionError:
        raise _gone() from None
    database.commit()
