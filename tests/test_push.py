"""Phone notifications: who may subscribe what, and who is pinged."""

import base64
from collections.abc import Callable, Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
import requests
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import cli
from app.db import get_engine
from app.local_time import LOCAL_ZONE
from app.models import Employee, Job, PushSubscription
from app.services import jobs
from app.services.messaging import notifications, push
from tests.test_users_api import log_in, new_client, new_user

NOW = datetime(2027, 1, 4, 12, 0, tzinfo=LOCAL_ZONE)
ENDPOINT = "https://fcm.googleapis.com/fcm/send/abc"


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def public_point() -> str:
    key = ec.generate_private_key(ec.SECP256R1()).public_key()
    return b64(
        key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    )


BROWSER = {"endpoint": ENDPOINT, "p256dh": public_point(), "auth": b64(b"0123456789abcdef")}


@pytest.fixture(autouse=True)
def clock(set_now: Callable[[datetime], None]) -> None:
    set_now(NOW)


@pytest.fixture
def keys(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Real keys, made the way the owner makes them."""
    monkeypatch.chdir(tmp_path)
    assert cli.main(["push-keys"]) == 0
    lines = dict(line.split("=", 1) for line in Path(cli.PUSH_KEYS_FILE).read_text().split())
    assert Path(cli.PUSH_KEYS_FILE).stat().st_mode & 0o777 == 0o600
    assert cli.main(["push-keys"]) == 1  # never overwritten
    monkeypatch.chdir(Path(__file__).resolve().parent.parent)
    for name, value in lines.items():
        monkeypatch.setenv(name, value)


@pytest.fixture
def dana(session: Session) -> Employee:
    account = new_user(session, "dana", operator_2c=True)
    return session.get_one(Employee, account.employee_id)


@pytest.fixture
def client(dana: Employee, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("COOKIE_SECURE", "true")
    with new_client() as client:
        assert log_in(client, "dana").status_code == 200
        yield client


class PushService:
    """Stands in for the browser maker's server, after the real encryption."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.status = 201

    def post(self, url: str, **kwargs: Any) -> requests.Response:
        self.calls.append({"url": url, **kwargs})
        response = requests.Response()
        response.status_code = self.status
        return response


@pytest.fixture
def service(monkeypatch: pytest.MonkeyPatch) -> PushService:
    fake = PushService()
    monkeypatch.setattr(requests, "post", fake.post)
    return fake


def deliver_all() -> None:
    while jobs.run_one(get_engine()):
        pass


def tell(session: Session, who: Employee) -> None:
    notifications.notify(session, [who.id], "test", {"secret": "wedding"})
    session.commit()


def test_without_keys_nothing_is_offered_or_queued(
    session: Session, dana: Employee, client: TestClient
) -> None:
    assert client.get("/me/push").json() == {"public_key": None}
    assert client.post("/me/push/subscribe", json=BROWSER).json() == {"code": "push_not_set_up"}

    tell(session, dana)

    assert session.scalars(select(Job)).all() == []


def test_a_subscribed_browser_is_pinged_without_content(
    keys: None, session: Session, dana: Employee, client: TestClient, service: PushService
) -> None:
    assert client.get("/me/push").json()["public_key"]
    assert client.post("/me/push/subscribe", json=BROWSER).status_code == 204

    tell(session, dana)
    deliver_all()

    [call] = service.calls
    assert call["url"] == ENDPOINT
    assert b"wedding" not in call["data"]  # and what is sent is encrypted anyway
    assert call["headers"]["authorization"].startswith("vapid ")


def test_a_logged_out_browser_gets_nothing(
    keys: None, session: Session, dana: Employee, client: TestClient, service: PushService
) -> None:
    client.post("/me/push/subscribe", json=BROWSER)
    assert client.post("/auth/logout").status_code == 204

    tell(session, dana)
    deliver_all()

    assert service.calls == []


def test_a_subscription_the_browser_gave_up_is_removed(
    keys: None,
    session: Session,
    dana: Employee,
    client: TestClient,
    service: PushService,
) -> None:
    client.post("/me/push/subscribe", json=BROWSER)
    service.status = 410

    tell(session, dana)
    deliver_all()

    session.expire_all()
    assert session.scalars(select(PushSubscription)).all() == []


def test_unsubscribing_removes_only_ones_own(
    keys: None, session: Session, client: TestClient
) -> None:
    client.post("/me/push/subscribe", json=BROWSER)
    new_user(session, "noa")
    with new_client() as other:
        assert log_in(other, "noa").status_code == 200
        other.post("/me/push/unsubscribe", json={"endpoint": ENDPOINT})
    assert len(session.scalars(select(PushSubscription)).all()) == 1

    client.post("/me/push/unsubscribe", json={"endpoint": ENDPOINT})

    session.expire_all()
    assert session.scalars(select(PushSubscription)).all() == []


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://fcm.googleapis.com/x",
        "https://localhost/x",
        "https://169.254.169.254/latest",
        "https://fcm.googleapis.com.evil.example/x",
        "https://evilfcm.googleapis.com.example/x",
        "https://fcm.googleapis.com:8443/x",
        "https://fcm.googleapis.com@evil.example/x",
        "https://evil.example\\@fcm.googleapis.com/x",
        "https://[bad/x",
    ],
)
def test_the_server_calls_only_known_push_services(
    keys: None, client: TestClient, endpoint: str
) -> None:
    response = client.post("/me/push/subscribe", json=BROWSER | {"endpoint": endpoint})

    assert response.json()["code"] == "unknown_push_service"


@pytest.mark.parametrize(
    "endpoint",
    [
        ENDPOINT,
        "https://web.push.apple.com/abc",
        "https://updates.push.services.mozilla.com/wpush/v2/abc",
        "https://wns2-am3p.notify.windows.com/w/?token=abc",
    ],
)
def test_the_real_services_are_accepted(endpoint: str) -> None:
    assert push.allowed_endpoint(endpoint)
