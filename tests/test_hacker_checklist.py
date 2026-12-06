"""What a stranger tries on a new app, point by point (docs/security-checklist.md).

Several points are proven by tests elsewhere; this file adds the rest and names each point,
so the list and the proof stay together. A failing test here is a hole, not a style issue.
"""

import ast
import re
import subprocess
from collections.abc import Callable, Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.main import app
from app.models import Absence, ApprovalStatus, Employee, PermissionRole, UserAccount
from app.serve import create_app
from tests.test_access import CONSTRAINT, PUBLIC, all_routes, client_of
from tests.test_limits import sign_up
from tests.test_users_api import log_in, new_client, new_user

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def worker(
    session: Session, monkeypatch: pytest.MonkeyPatch, set_now: Callable[[datetime], None]
) -> Iterator[tuple[TestClient, UserAccount]]:
    monkeypatch.setenv("COOKIE_SECURE", "true")
    yield from client_of(session, "dana")


# 1. Type /admin


def test_1_there_is_no_hidden_admin_area(tmp_path: Path) -> None:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html>")
    site = TestClient(create_app(tmp_path))

    # The page is only the app's shell; the data it shows comes from requests that check
    # permission (tests/test_access.py, tests/test_users_api.py).
    assert site.get("/admin").text == "<!doctype html>"
    for address in ("/api/admin", "/api/docs", "/api/openapi.json", "/api/redoc"):
        assert site.get(address).status_code == 404, address


# 3. An API key in the browser

SECRET_PATTERNS = [
    re.compile(pattern)
    for pattern in (
        r"postgres(ql)?(\+\w+)?://[^\s\"'`]*:[^\s\"'`]*@",  # a connection string with a password
        r"PRIVATE[_ ]KEY",
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
        r"\bsk-[A-Za-z0-9]{20,}",
        r"\bAKIA[0-9A-Z]{16}\b",
        r"\bgh[pousr]_[A-Za-z0-9]{30,}",
    )
]


def browser_files() -> list[Path]:
    """Everything that is sent to a browser: the sources and, when built, the bundle."""
    web = ROOT / "frontend"
    found = [*(web / "src").rglob("*.ts"), *(web / "src").rglob("*.tsx"), web / "index.html"]
    found += [path for path in (web / "public").rglob("*") if path.is_file()]
    found += [path for path in (web / "dist").rglob("*") if path.suffix in {".js", ".html"}]
    return found


def test_3_no_secret_reaches_the_browser() -> None:
    leaks = [
        f"{path.relative_to(ROOT)}: {pattern.pattern}"
        for path in browser_files()
        for pattern in SECRET_PATTERNS
        if pattern.search(path.read_text(errors="ignore"))
    ]

    assert leaks == []


def test_3_the_browser_reads_no_setting_but_public_ones() -> None:
    """Vite puts only `VITE_` variables into the bundle; none of ours is a secret."""
    used = {
        name
        for path in browser_files()
        for name in re.findall(r"import\.meta\.env\.(\w+)", path.read_text(errors="ignore"))
    }

    assert used <= {"DEV", "PROD", "MODE", "BASE_URL", "SSR"}


# 4. Edit the price, and 8. Admin at sign-up: the client cannot grant itself anything


def test_8_signing_up_as_a_manager_gives_an_ordinary_pending_account(
    session: Session, worker: tuple[TestClient, UserAccount]
) -> None:
    with new_client() as stranger:
        extra = {
            "permission_role": "manager",
            "is_shift_manager": True,
            "employee_id": 1,
            "must_change_password": False,
            "status": "approved",
        }
        response = sign_up(stranger, 7, extra)  # type: ignore[arg-type]
        assert (response.status_code, response.json()) == (201, {"status": "pending"})
        assert log_in(stranger, "new7").json()["code"] == "pending_approval"

    account = session.scalars(select(UserAccount).where(UserAccount.username == "new7")).one()
    assert account.employee_id is None


def test_4_a_worker_cannot_set_what_only_a_manager_decides(
    session: Session, worker: tuple[TestClient, UserAccount]
) -> None:
    client, account = worker
    me = session.get_one(Employee, account.employee_id)
    before = (me.permission_role, me.shifts_per_week, me.is_shift_manager)

    # Fields a request does not know are refused, not ignored.
    forged = client.post("/absences", json=CONSTRAINT | {"status": "approved", "approved": True})
    assert (forged.status_code, forged.json()["code"]) == (422, "invalid_input")
    # An absence a worker asks for waits for a manager.
    asked = client.post("/absences", json=CONSTRAINT)
    assert asked.status_code == 201, asked.text
    assert session.get_one(Absence, asked.json()["id"]).status == ApprovalStatus.PENDING

    # Their own week accepts a number of shifts, never a contract or a role.
    client.put(
        "/me/weeks/2027-01-10/desired-shifts",
        json={"count": 1, "version": None, "shifts_per_week": 9, "permission_role": "manager"},
    )
    session.refresh(me)
    assert (me.permission_role, me.shifts_per_week, me.is_shift_manager) == before
    assert client.get("/users").status_code == 403


# 5. Order -1 items: every amount has both ends, and no number can crash a request

# Numbers that only find a record: a wrong one finds nothing.
LOOKUP = re.compile(r"(_id|_ids|version|number|before)$")


def unbounded_numbers(schema: dict[str, Any], where: str, seen: set[str]) -> list[str]:
    if "$ref" in schema:
        name = schema["$ref"].split("/")[-1]
        if name in seen:
            return []
        seen.add(name)
        return unbounded_numbers(app.openapi()["components"]["schemas"][name], name, seen)
    found = []
    if schema.get("type") in {"integer", "number"} and not LOOKUP.search(where):
        low = "minimum" in schema or "exclusiveMinimum" in schema
        high = "maximum" in schema or "exclusiveMaximum" in schema
        if not (low and high):
            found.append(where)
    for key, value in schema.get("properties", {}).items():
        found += unbounded_numbers(value, f"{where}.{key}", seen)
    items = [schema["items"]] if "items" in schema else []
    for part in [*schema.get("anyOf", []), *items]:
        found += unbounded_numbers(part, where, seen)
    return found


def test_5_every_amount_a_request_accepts_has_a_lowest_and_a_highest_value() -> None:
    found = []
    for path, operations in app.openapi()["paths"].items():
        for method, operation in operations.items():
            where = f"{method.upper()} {path}"
            for content in operation.get("requestBody", {}).get("content", {}).values():
                found += unbounded_numbers(content["schema"], where, set())
            for parameter in operation.get("parameters", []):
                if parameter["in"] in {"query", "path"}:
                    where_in = f"{where} {parameter['name']}"
                    found += unbounded_numbers(parameter["schema"], where_in, set())

    assert sorted(set(found)) == []


@pytest.fixture
def office(session: Session, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("COOKIE_SECURE", "true")
    new_user(session, "boss", permission_role=PermissionRole.MANAGER, is_operator=False)
    with new_client() as client:
        assert log_in(client, "boss").status_code == 200
        yield client


@pytest.mark.parametrize("number", [-1, 0, 2**63])
def test_5_no_number_in_an_address_crashes_a_request(office: TestClient, number: int) -> None:
    """Every request a manager may call, with this number in every blank of its address."""
    crashed = []
    for method, path in sorted(all_routes() - PUBLIC):
        url = re.sub(
            r"\{(\w+)\}",
            lambda blank: "2027-01-10" if blank[1] == "week_start" else str(number),
            path,
        )
        if method == "POST" and path.endswith("/logout"):
            continue  # would end this session for the rest of the loop
        response = office.request(method, url, json={})
        if response.status_code >= 500:
            crashed.append(f"{method} {url}")

    assert crashed == []


# 6. Fake a payment: a worker cannot approve their own kilometres or absence (the approving
# requests are manager-only: tests/test_users_api.py). 7. Redeem it 100 times: see the
# table in docs/security-checklist.md for the "only once" tests.

# 11. A script in your username


def test_11_markup_in_a_name_is_stored_and_returned_as_text(
    session: Session, worker: tuple[TestClient, UserAccount]
) -> None:
    script = '<img src=x onerror="alert(1)">'
    with new_client() as stranger:
        assert sign_up(stranger, 8, {"first_name": script}).status_code == 201

    boss = new_user(session, "boss", permission_role=PermissionRole.MANAGER, is_operator=False)
    with new_client() as office:
        assert log_in(office, boss.username).status_code == 200
        listed = office.get("/signups").json()
    names = [entry["first_name"] for entry in listed["signups"]]
    assert script in names


def test_11_the_page_may_run_only_its_own_scripts(tmp_path: Path) -> None:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html>")
    policy = TestClient(create_app(tmp_path)).get("/").headers["content-security-policy"]

    assert "script-src 'self'" in policy
    assert "unsafe-inline" not in policy.split("script-src")[1].split(";")[0]


MARKUP = r"dangerouslySetInnerHTML|\.innerHTML\s*=|outerHTML|insertAdjacentHTML"


def test_11_the_screens_never_insert_markup() -> None:
    sources = [*(ROOT / "frontend/src").rglob("*.tsx"), *(ROOT / "frontend/src").rglob("*.ts")]
    found = [
        str(path.relative_to(ROOT))
        for path in sources
        if re.search(
            r"dangerouslySetInnerHTML|\.innerHTML\s*=|outerHTML|insertAdjacentHTML",
            path.read_text(),
        )
    ]

    assert found == []


# 12. Upload a non-photo: nothing accepts a file


def test_12_no_request_accepts_a_file() -> None:
    kinds = {
        kind
        for operations in app.openapi()["paths"].values()
        for operation in operations.values()
        for kind in operation.get("requestBody", {}).get("content", {})
    }

    assert kinds <= {"application/json"}


# 13. .env in Git


def test_13_no_settings_file_was_ever_committed() -> None:
    history = subprocess.run(
        ["git", "log", "--all", "--name-only", "--format="],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    committed = {Path(name).name for name in history}

    assert not {name for name in committed if re.fullmatch(r"\.env(\..+)?", name)} - {
        ".env.example"
    }


# 14. Query your database: SQL is never built from text


def test_14_no_sql_is_built_by_joining_text() -> None:
    """Values always go in as parameters. Psycopg's `sql.SQL(...).format`, which quotes
    names and values itself, is the one allowed way to build a statement (`release.py`).
    Migrations are left out: they join only constants written in them, never input.
    """
    found = []
    tracked = subprocess.run(
        ["git", "ls-files", "app"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.splitlines()
    for path in [ROOT / name for name in tracked if name.endswith(".py")]:
        for node in ast.walk(ast.parse(path.read_text())):
            if not isinstance(node, ast.Call):
                continue
            name = getattr(node.func, "attr", getattr(node.func, "id", ""))
            if name not in {"text", "execute", "exec_driver_sql"} or not node.args:
                continue
            first = node.args[0]
            built = isinstance(first, ast.JoinedStr | ast.BinOp) or (
                isinstance(first, ast.Call)
                and getattr(first.func, "attr", "") == "format"
                and isinstance(getattr(first.func, "value", None), ast.Constant)
            )
            if built:
                found.append(f"{path.relative_to(ROOT)}:{node.lineno}")

    assert found == []


def test_14_quotes_in_text_are_just_text(
    session: Session, worker: tuple[TestClient, UserAccount]
) -> None:
    client, _ = worker
    attack = "x'); DROP TABLE employee; --"

    saved = client.post("/constraints", json=CONSTRAINT | {"reason": attack})

    assert saved.status_code == 201, saved.text
    assert saved.json()["reason"] == attack
    assert session.scalar(select(Employee).limit(1)) is not None
