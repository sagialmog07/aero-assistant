"""The coordinator's weekly priorities: adding, removing, the database's rules, whether each
is met and why not, and the scheduler following them (`app/services/planning/priorities.py`).
"""

from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import local_time
from app.models import (
    Employee,
    PermissionRole,
    PriorityKind,
    SchedulePriority,
    ShiftDemand,
)
from app.services.people.permissions import NotAManagerError
from app.services.planning import constraints, priorities, scheduling, submissions
from app.services.planning.priorities import PriorityReason as Reason
from app.services.rostering import assignments, shifts
from tests.factories import TOOL_2C, TOOL_3B
from tests.test_scheduling import MONDAY, WEEK, add_person, add_shift, lead, roster
from tests.test_users_api import log_in, new_client, new_user

TUESDAY = MONDAY + timedelta(days=1)
WEDNESDAY = MONDAY + timedelta(days=2)
NEXT_WEEK = WEEK + timedelta(days=7)
URL = f"/weeks/{WEEK}/priorities"
SetNow = Callable[[datetime], None]


@pytest.fixture(autouse=True)
def clock(set_now: SetNow) -> None:
    pass  # the default "now", 28 December 2026: the week is still ahead


@pytest.fixture
def boss(session: Session) -> Employee:
    return add_person(
        session,
        "boss",
        permission_role=PermissionRole.MANAGER,
        is_operator=False,
        operator_2c=False,
    )


def add(session: Session, boss: Employee, kind: PriorityKind, **fields: Any) -> SchedulePriority:
    return priorities.add(session, boss, WEEK, kind, **fields)


def status(session: Session, boss: Employee) -> list[tuple[bool, Reason | None]]:
    return [(s.met, s.reason) for s in priorities.week_priorities(session, boss, WEEK)]


def put(
    session: Session, boss: Employee, shift: ShiftDemand, person: Employee, pos: int = 1
) -> None:
    slot = next(s for s in shift.slots if s.job_role == "operator" and s.position == pos)
    assignments.assign(session, boss, slot, person, confirm_unavailable=True)


def on_shift(session: Session, boss: Employee, person: Employee, shift: ShiftDemand) -> None:
    add(session, boss, PriorityKind.PERSON_ON_SHIFT, employee_id=person.id, shift_id=shift.id)


# --- adding and removing ---


def test_each_kind_is_added_and_listed(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana")
    shift = add_shift(session, boss)
    on_shift(session, boss, dana, shift)
    add(session, boss, PriorityKind.PERSON_NOT_ON_DAY, employee_id=dana.id, day=TUESDAY.date())
    certified = PriorityKind.CERTIFIED_ON_SHIFT
    add(session, boss, certified, shift_id=shift.id, certification_tool_id=TOOL_3B, count=1)
    add(session, boss, PriorityKind.NOT_DAYS_IN_A_ROW, employee_id=dana.id)

    listed = priorities.week_priorities(session, boss, WEEK)

    assert [entry.row.kind for entry in listed] == list(PriorityKind)
    assert listed[0].employee == dana and listed[0].shift == shift
    assert all(entry.created_by == boss for entry in listed)


@pytest.mark.parametrize(
    ("kind", "fields"),
    [
        (PriorityKind.PERSON_ON_SHIFT, {"employee_id": "dana"}),  # no shift
        (PriorityKind.PERSON_NOT_ON_DAY, {"employee_id": "dana", "shift_id": "shift"}),
        (PriorityKind.CERTIFIED_ON_SHIFT, {"shift_id": "shift", "certification_tool_id": TOOL_3B}),
        (PriorityKind.NOT_DAYS_IN_A_ROW, {"employee_id": "dana", "count": 1}),
    ],
)
def test_the_fields_must_match_the_kind(
    session: Session, boss: Employee, kind: PriorityKind, fields: dict[str, Any]
) -> None:
    named = {"dana": lead(session, "dana").id, "shift": add_shift(session, boss).id}
    values = {key: named.get(value, value) for key, value in fields.items()}

    with pytest.raises(priorities.PriorityFieldsError):
        add(session, boss, kind, **values)


def test_the_count_has_limits(session: Session, boss: Employee) -> None:
    shift = add_shift(session, boss)
    for count in (0, 11):
        with pytest.raises(priorities.PriorityFieldsError):
            add(
                session,
                boss,
                PriorityKind.CERTIFIED_ON_SHIFT,
                shift_id=shift.id,
                certification_tool_id=TOOL_2C,
                count=count,
            )


def test_the_shift_must_be_in_the_week_and_not_cancelled(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana")
    later = add_shift(session, boss, MONDAY + timedelta(days=7))
    cancelled = add_shift(session, boss)
    shifts.cancel_shift(session, boss, cancelled, shifts.CancelLabel.CANCELLED, "סיבה")

    for shift in (later, cancelled):
        with pytest.raises(priorities.ShiftNotInWeekError):
            on_shift(session, boss, dana, shift)


def test_the_day_must_be_in_the_week(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana")
    with pytest.raises(priorities.DayNotInWeekError):
        add(session, boss, PriorityKind.PERSON_NOT_ON_DAY, employee_id=dana.id, day=NEXT_WEEK)


def test_the_person_must_be_schedulable(session: Session, boss: Employee) -> None:
    gone = lead(session, "gone")
    gone.deactivated_at = MONDAY - timedelta(days=30)
    gone.deactivated_by_id = boss.id
    session.flush()

    for person_id in (gone.id, boss.id, 999_999):  # left; no job role; no such person
        with pytest.raises(priorities.EmployeeNotSchedulableError):
            add(session, boss, PriorityKind.NOT_DAYS_IN_A_ROW, employee_id=person_id)


def test_the_same_wish_twice_is_refused(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana")
    add(session, boss, PriorityKind.NOT_DAYS_IN_A_ROW, employee_id=dana.id)

    with pytest.raises(priorities.DuplicatePriorityError):
        add(session, boss, PriorityKind.NOT_DAYS_IN_A_ROW, employee_id=dana.id)
    assert len(priorities.week_priorities(session, boss, WEEK)) == 1  # the session still works


def test_at_most_fifty_a_week(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana")
    days = [WEEK + timedelta(days=n) for n in range(7)]
    people = [lead(session, f"p{n}") for n in range(8)]
    for person in people:
        for day in days:
            kind = PriorityKind.PERSON_NOT_ON_DAY
            if len(priorities.week_priorities(session, boss, WEEK)) < priorities.MAX_PER_WEEK:
                add(session, boss, kind, employee_id=person.id, day=day)

    with pytest.raises(priorities.TooManyPrioritiesError):
        add(session, boss, PriorityKind.NOT_DAYS_IN_A_ROW, employee_id=dana.id)


def test_removing(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana")
    row = add(session, boss, PriorityKind.NOT_DAYS_IN_A_ROW, employee_id=dana.id)

    with pytest.raises(priorities.PriorityNotFoundError):
        priorities.remove(session, boss, NEXT_WEEK, row.id)  # not that week's
    priorities.remove(session, boss, WEEK, row.id)

    assert priorities.week_priorities(session, boss, WEEK) == []
    with pytest.raises(priorities.PriorityNotFoundError):
        priorities.remove(session, boss, WEEK, row.id)


def test_only_a_general_manager(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana")
    with pytest.raises(NotAManagerError):
        priorities.add(session, dana, WEEK, PriorityKind.NOT_DAYS_IN_A_ROW, employee_id=dana.id)
    with pytest.raises(NotAManagerError):
        priorities.week_priorities(session, dana, WEEK)
    with pytest.raises(NotAManagerError):
        priorities.remove(session, dana, WEEK, 1)


# --- what the database itself refuses ---


def insert(session: Session, boss: Employee, **fields: Any) -> None:
    values = {
        "week_start": WEEK,
        "kind": "not_days_in_a_row",
        "employee_id": boss.id,
        "shift_demand_id": None,
        "day": None,
        "certification_tool_id": None,
        "count": None,
        "created_by_id": boss.id,
        "created_at": local_time.now(),
    } | fields
    with session.begin_nested():
        session.execute(
            text(
                "INSERT INTO schedule_priority (week_start, kind, employee_id, shift_demand_id,"
                " day, certification_tool_id, count, created_by_id, created_at)"
                " VALUES (:week_start, :kind, :employee_id, :shift_demand_id, :day,"
                " :certification_tool_id, :count,"
                " :created_by_id, :created_at)"
            ),
            values,
        )


@pytest.mark.parametrize(
    "fields",
    [
        {"count": 2},  # a field the kind does not use
        {"kind": "person_on_shift"},  # without its shift
        {"kind": "certified_on_shift", "employee_id": None, "certification_tool_id": 2, "count": 1},
        {"week_start": MONDAY.date()},  # not a Sunday
        {"kind": "person_not_on_day", "day": NEXT_WEEK},  # a day outside the week
        {"kind": "something_else"},
    ],
)
def test_the_database_refuses_a_wrong_row(
    session: Session, boss: Employee, fields: dict[str, Any]
) -> None:
    with pytest.raises(IntegrityError):
        insert(session, boss, **fields)


def test_the_database_refuses_the_same_wish_twice(session: Session, boss: Employee) -> None:
    insert(session, boss)
    with pytest.raises(IntegrityError):
        insert(session, boss)


def test_a_count_outside_its_range_is_refused(session: Session, boss: Employee) -> None:
    shift = add_shift(session, boss)
    fields = {"kind": "certified_on_shift", "employee_id": None, "certification_tool_id": 2}
    with pytest.raises(IntegrityError):
        insert(session, boss, shift_demand_id=shift.id, count=11, **fields)


# --- person on a shift: met, and why not ---


def test_person_on_a_shift_met(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana")
    shift = add_shift(session, boss)
    on_shift(session, boss, dana, shift)
    assert status(session, boss) == [(False, Reason.POSITION_FREE)]

    put(session, boss, shift, dana)

    assert status(session, boss) == [(True, None)]


def test_no_position_left(session: Session, boss: Employee) -> None:
    dana, noa = lead(session, "dana"), lead(session, "noa")
    shift = add_shift(session, boss)
    on_shift(session, boss, dana, shift)
    put(session, boss, shift, noa)

    assert status(session, boss) == [(False, Reason.NO_POSITION_LEFT)]


def test_not_qualified(session: Session, boss: Employee) -> None:
    three_b = add_person(session, "aviv", operator_2c=False, operator_3b=True)
    on_shift(session, boss, three_b, add_shift(session, boss))

    assert status(session, boss) == [(False, Reason.NOT_QUALIFIED)]


def test_not_available(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana")
    shift = add_shift(session, boss)
    on_shift(session, boss, dana, shift)
    constraints.add_constraint(
        session, boss, employee_id=dana.id, start_at=MONDAY, end_at=TUESDAY, reason="x"
    )

    assert status(session, boss) == [(False, Reason.NOT_AVAILABLE)]


def test_short_rest(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana")
    early = add_shift(session, boss, MONDAY - timedelta(hours=10))
    put(session, boss, early, dana)
    shift = add_shift(session, boss)
    on_shift(session, boss, dana, shift)

    assert status(session, boss) == [(False, Reason.SHORT_REST)]


def test_at_their_number(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana")
    submissions.set_desired_shifts(session, boss, dana.id, WEEK, 1)
    put(session, boss, add_shift(session, boss, WEDNESDAY), dana)
    shift = add_shift(session, boss)
    on_shift(session, boss, dana, shift)

    assert status(session, boss) == [(False, Reason.AT_THEIR_NUMBER)]


def test_a_cancelled_shift_is_gone(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana")
    shift = add_shift(session, boss)
    on_shift(session, boss, dana, shift)
    shifts.cancel_shift(session, boss, shift, shifts.CancelLabel.CANCELLED, "סיבה")

    [entry] = priorities.week_priorities(session, boss, WEEK)

    assert (entry.met, entry.reason, entry.shift) == (False, Reason.SHIFT_GONE, None)


def test_a_deactivated_person_cannot_be_scheduled(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana")
    on_shift(session, boss, dana, add_shift(session, boss))
    dana.deactivated_at = MONDAY - timedelta(days=1)
    dana.deactivated_by_id = boss.id
    session.flush()

    assert status(session, boss) == [(False, Reason.NOT_SCHEDULABLE)]


# --- person not on a day, and not two days in a row ---


def not_on_monday(session: Session, boss: Employee, person: Employee) -> None:
    add(session, boss, PriorityKind.PERSON_NOT_ON_DAY, employee_id=person.id, day=MONDAY.date())


def test_not_on_a_day_met(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana")
    put(session, boss, add_shift(session, boss, TUESDAY), dana)
    not_on_monday(session, boss, dana)

    assert status(session, boss) == [(True, None)]


def test_not_on_a_day_another_could_take_it(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana")
    lead(session, "noa")
    put(session, boss, add_shift(session, boss), dana)
    not_on_monday(session, boss, dana)

    assert status(session, boss) == [(False, Reason.ANOTHER_COULD_TAKE_IT)]


def test_not_on_a_day_nobody_else(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana")
    add_person(session, "noa")  # not a shift manager, so not for the lead position
    put(session, boss, add_shift(session, boss), dana)
    not_on_monday(session, boss, dana)

    assert status(session, boss) == [(False, Reason.NOBODY_ELSE)]


def test_not_on_a_day_once_the_shift_started(
    session: Session, boss: Employee, set_now: SetNow
) -> None:
    dana = lead(session, "dana")
    lead(session, "noa")
    put(session, boss, add_shift(session, boss), dana)
    not_on_monday(session, boss, dana)
    set_now(MONDAY + timedelta(hours=1))

    assert status(session, boss) == [(False, Reason.SHIFT_STARTED)]


def test_two_days_in_a_row(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana")
    lead(session, "noa")
    add(session, boss, PriorityKind.NOT_DAYS_IN_A_ROW, employee_id=dana.id)
    put(session, boss, add_shift(session, boss), dana)
    assert status(session, boss) == [(True, None)]

    put(session, boss, add_shift(session, boss, WEDNESDAY), dana)
    assert status(session, boss) == [(True, None)]  # a day between

    put(session, boss, add_shift(session, boss, TUESDAY), dana)
    assert status(session, boss) == [(False, Reason.ANOTHER_COULD_TAKE_IT)]


# --- certified people on a shift ---


def certified(session: Session, boss: Employee, shift: ShiftDemand, count: int) -> None:
    kind = PriorityKind.CERTIFIED_ON_SHIFT
    add(session, boss, kind, shift_id=shift.id, certification_tool_id=TOOL_3B, count=count)


def test_certified_met(session: Session, boss: Employee) -> None:
    both = lead(session, "dana", operator_3b=True)
    shift = add_shift(session, boss, operators=2)
    certified(session, boss, shift, 1)
    assert status(session, boss) == [(False, Reason.POSITION_FREE)]

    put(session, boss, shift, both)

    assert status(session, boss) == [(True, None)]


def test_certified_too_few_positions(session: Session, boss: Employee) -> None:
    shift = add_shift(session, boss)  # one operator and one technician
    certified(session, boss, shift, 3)

    assert status(session, boss) == [(False, Reason.TOO_FEW_POSITIONS)]


def test_certified_nobody_free(session: Session, boss: Employee) -> None:
    add_person(session, "dana")  # 2c only
    shift = add_shift(session, boss)
    certified(session, boss, shift, 1)

    assert status(session, boss) == [(False, Reason.NO_POSITION_LEFT)]


# --- the scheduler follows them ---


@pytest.mark.parametrize("seed", range(5))
def test_a_run_puts_the_wished_person_on_the_shift(
    session: Session, boss: Employee, seed: int
) -> None:
    lead(session, "dana", shifts_per_week=3)  # below her contract: step 3 would pick her
    noa = lead(session, "noa")
    shift = add_shift(session, boss)
    on_shift(session, boss, noa, shift)

    scheduling.run_week(session, boss, WEEK, seed=seed)

    assert roster(session)[(shift.id, "operator", 1)] == noa.id
    assert status(session, boss) == [(True, None)]


@pytest.mark.parametrize("seed", range(5))
def test_a_run_keeps_two_days_apart(session: Session, boss: Employee, seed: int) -> None:
    dana, noa = lead(session, "dana"), lead(session, "noa")
    put(session, boss, add_shift(session, boss), dana)  # Monday, before the run
    tuesday = add_shift(session, boss, TUESDAY)
    add(session, boss, PriorityKind.NOT_DAYS_IN_A_ROW, employee_id=dana.id)

    scheduling.run_week(session, boss, WEEK, seed=seed)

    assert roster(session)[(tuesday.id, "operator", 1)] == noa.id


def test_a_run_counts_certified_people_already_on_the_shift(
    session: Session, boss: Employee
) -> None:
    held = scheduling.assignments_around(session, WEEK, [])
    assert scheduling.as_priorities(session, WEEK, held) == ()
    shift = add_shift(session, boss, operators=2)
    put(session, boss, shift, lead(session, "dana", operator_3b=True))
    certified(session, boss, shift, 2)

    held = scheduling.assignments_around(session, WEEK, [shift])
    [wish] = scheduling.as_priorities(session, WEEK, held)

    assert (wish.kind, wish.certification, wish.count, wish.already) == (
        "certified_on_shift",
        TOOL_3B,
        2,
        1,
    )


# --- the requests ---


@pytest.fixture
def clients(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[TestClient, TestClient, dict[str, int]]]:
    """A logged-in manager and worker, and the ids of a worker and a shift."""
    monkeypatch.setenv("COOKIE_SECURE", "true")
    office_account = new_user(
        session, "boss", permission_role=PermissionRole.MANAGER, is_operator=False
    )
    dana_account = new_user(session, "dana", operator_2c=True, is_shift_manager=True)
    boss = session.get_one(Employee, office_account.employee_id)
    shift = add_shift(session, boss)
    session.commit()
    assert dana_account.employee_id is not None
    ids = {"dana": dana_account.employee_id, "shift": shift.id}
    with new_client() as office, new_client() as worker:
        assert log_in(office, "boss").status_code == 200
        assert log_in(worker, "dana").status_code == 200
        yield office, worker, ids


Clients = tuple[TestClient, TestClient, dict[str, int]]


def test_add_list_remove(clients: Clients) -> None:
    office, _, ids = clients
    body = {"kind": "person_on_shift", "employee_id": ids["dana"], "shift_id": ids["shift"]}

    added = office.post(URL, json=body)

    assert added.status_code == 201
    entry = added.json()
    assert (entry["kind"], entry["met"], entry["reason"]) == (
        "person_on_shift",
        False,
        "position_free",
    )
    assert entry["person"]["first_name"] and entry["shift"]["shift_id"] == ids["shift"]
    assert entry["created_by"]["first_name"]
    assert [p["id"] for p in office.get(URL).json()["priorities"]] == [entry["id"]]
    assert office.delete(f"{URL}/{entry['id']}").status_code == 204
    assert office.get(URL).json()["priorities"] == []
    assert office.delete(f"{URL}/{entry['id']}").json()["code"] == "priority_not_found"


@pytest.mark.parametrize(
    ("body", "code"),
    [
        (
            {"kind": "person_not_on_day", "employee_id": "dana", "day": str(NEXT_WEEK)},
            "day_not_in_week",
        ),
        ({"kind": "not_days_in_a_row", "employee_id": 999_999}, "employee_not_schedulable"),
        (
            {
                "kind": "certified_on_shift",
                "shift_id": 999_999,
                "certification_tool_id": 2,
                "count": 1,
            },
            "shift_not_in_week",
        ),
    ],
)
def test_refused_with_a_code(clients: Clients, body: dict[str, Any], code: str) -> None:
    office, _, ids = clients
    body = {
        key: ids.get(value, value) if isinstance(value, str) else value
        for key, value in body.items()
    }

    response = office.post(URL, json=body)

    assert (response.status_code, response.json()["code"]) == (422, code)


def test_the_same_wish_twice_is_a_conflict(clients: Clients) -> None:
    office, _, ids = clients
    body = {"kind": "not_days_in_a_row", "employee_id": ids["dana"]}
    assert office.post(URL, json=body).status_code == 201

    response = office.post(URL, json=body)

    assert (response.status_code, response.json()["code"]) == (409, "duplicate_priority")


@pytest.mark.parametrize(
    "body",
    [
        {"kind": "not_days_in_a_row", "employee_id": 1, "day": "2027-01-11"},  # not for this kind
        {"kind": "certified_on_shift", "shift_id": 1, "certification_tool_id": 2, "count": 11},
        {"kind": "person_on_moon", "employee_id": 1},
        {"kind": "not_days_in_a_row", "employee_id": 2**31},
    ],
)
def test_a_malformed_request_is_refused(clients: Clients, body: dict[str, Any]) -> None:
    office, _, _ = clients

    assert office.post(URL, json=body).status_code == 422


def test_an_employee_can_neither_see_nor_change(clients: Clients) -> None:
    _, worker, ids = clients
    body = {"kind": "not_days_in_a_row", "employee_id": ids["dana"]}

    assert worker.get(URL).status_code == 403
    assert worker.post(URL, json=body).status_code == 403
    assert worker.delete(f"{URL}/1").status_code == 403


def test_a_week_starts_on_sunday(clients: Clients) -> None:
    office, _, _ = clients

    assert office.get(f"/weeks/{MONDAY.date()}/priorities").status_code == 422
