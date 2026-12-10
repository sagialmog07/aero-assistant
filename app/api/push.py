"""Letting a browser ask for phone notifications."""

from fastapi import APIRouter, status
from pydantic import BaseModel, Field

from app.api.deps import DatabaseSession, ReadyLogin
from app.api.errors import ApiError
from app.config import get_settings
from app.services.messaging import push

router = APIRouter(tags=["notifications"])


class PushConfig(BaseModel):
    public_key: str | None  # empty: phone notifications are not set up


class Subscription(BaseModel):
    endpoint: str = Field(min_length=1, max_length=1000)
    p256dh: str = Field(min_length=1, max_length=200, pattern=r"^[A-Za-z0-9_=-]+$")
    auth: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_=-]+$")


class Endpoint(BaseModel):
    endpoint: str = Field(min_length=1, max_length=1000)


@router.get("/me/push")
def push_config(login: ReadyLogin) -> PushConfig:
    return PushConfig(public_key=get_settings().vapid_public_key if push.enabled() else None)


@router.post("/me/push/subscribe", status_code=status.HTTP_204_NO_CONTENT)
def subscribe(body: Subscription, login: ReadyLogin, database: DatabaseSession) -> None:
    if not push.enabled():
        raise ApiError(status.HTTP_409_CONFLICT, "push_not_set_up")
    try:
        push.subscribe(database, login.user_session, body.endpoint, body.p256dh, body.auth)
    except push.UnknownPushServiceError:
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "unknown_push_service") from None
    database.commit()


@router.post("/me/push/unsubscribe", status_code=status.HTTP_204_NO_CONTENT)
def unsubscribe(body: Endpoint, login: ReadyLogin, database: DatabaseSession) -> None:
    push.unsubscribe(database, login.user_session, body.endpoint)
    database.commit()
