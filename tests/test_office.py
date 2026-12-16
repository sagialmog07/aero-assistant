"""Office work (אנשי משרד): requirements for a day, staffed by hand, never beside a shift."""

from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.local_time import LOCAL_ZONE
from app.models import (
    Assignment,
    AuditEntry,
    Employee,
    JobRole,
    OfficeAssignment,
    OfficeDuty,
    PermissionRole,
)
from app.services.planning import constraints, scheduling
from app.services.rostering import assignments, office
from tests.factories import TOOL_2C
from tests.test_missions import make_shift, slot_of
from tests.test_scheduling import WEEK, add_person, add_shift
from tests.test_shifts_api import create
from tests.test_users_api import log_in, new_client, new_user

pytestmark = pytest.mark.usefixtures("shift_car")

TUESDAY = datetime(2027, 1, 12, tzinfo=LOCAL_ZONE)  # NEW_SHIFT runs 08:00 to 16:00 that day
MONDAY = datetime(2027, 1, 11, 8, 0, tzinfo=LOCAL_ZONE)


def hours(day: datetime, start: int, end: int) -> dict[str, str]:
    return {
        "start_at": day.replace(hour=start).isoformat(),
        "end_at": day.replace(hour=end).isoformat(),
    }


def duty_body(
    day: datetime = TUESDAY, start: int = 9, end: int = 18, **fields: Any
) -> dict[str, Any]:
    return {
        "job_role": "operator",
        "headcount": 2,
        "project_number": "P-1",
        **hours(day, start, end),
        **fields,
    }


@pytest.fixture
def crew(session: Session) -> dict[str, Employee]:
    names: dict[str, dict[str, Any]] = {
        "boss": {"permission_role": PermissionRole.MANAGER, "is_operator": False},
        "dana": {"operator_2c": True},
        "noa": {"operator_2c": True},
        "tal": {"is_operator": False, "is_technician": True, "technician_2c": True},
    }
    return {
        name: session.get_one(Employee, new_user(session, name, **fields).employee_id)
        for name, fields in names.items()
    }


def client_for(name: str) -> Iterator[TestClient]:
    with new_client() as client:
        assert log_in(client, name).status_code == 200
        yield client


@pytest.fixture
def boss(crew: dict[str, Employee]) -> Iterator[TestClient]:
    yield from client_for("boss")


@pytest.fixture
def dana_client(crew: dict[str, Employee]) -> Iterator[TestClient]:
    yield from client_for("dana")


def code(response: Any) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


def make_duty(boss: TestClient, **fields: Any) -> dict[str, Any]:
    response = boss.post("/office-duties", json=duty_body(**fields))
    assert response.status_code == 201, response.json()
    made: dict[str, Any] = response.json()
    return made


def put_person(
    boss: TestClient, duty: dict[str, Any], crew: dict[str, Employee], name: str, **extra: Any
) -> Any:
    return boss.post(
        f"/office-duties/{duty['id']}/people", json={"employee_id": crew[name].id, **extra}
    )


# Creating and listing


def test_a_manager_adds_a_duty_and_sees_it_in_its_week(boss: TestClient) -> None:
    duty = make_duty(boss)

    listed = boss.get("/weeks/2027-01-10/office-duties").json()

    assert [d["id"] for d in listed] == [duty["id"]]
    assert (listed[0]["job_role"], listed[0]["headcount"], listed[0]["project_number"]) == (
        "operator",
        2,
        "P-1",
    )
    assert listed[0]["people"] == []
    # Another week does not show it.
    assert boss.get("/weeks/2027-01-17/office-duties").json() == []


def test_the_project_number_is_optional(boss: TestClient) -> None:
    body = duty_body()
    del body["project_number"]

    response = boss.post("/office-duties", json=body)

    assert response.status_code == 201
    assert response.json()["project_number"] is None


@pytest.mark.parametrize(
    "changes",
    [
        {"headcount": 0},
        {"headcount": 21},
        {"project_number": ""},
        {"project_number": "x" * 21},
        {"job_role": "pilot"},
        {"start_at": "2027-01-12T09:00:00", "end_at": "2027-01-12T18:00:00"},  # no time zone
        {"end_at": "2027-01-12T09:00:00+02:00"},  # ends when it starts
        {"end_at": "2027-01-13T10:00:00+02:00"},  # longer than a day
        {"colour": "red"},
    ],
)
def test_bad_duties_are_refused(boss: TestClient, changes: dict[str, Any]) -> None:
    response = boss.post("/office-duties", json=duty_body() | changes)

    assert response.status_code == 422


def test_a_duty_is_written_to_the_audit_log(session: Session, boss: TestClient) -> None:
    duty = make_duty(boss)

    boss.put(
        f"/office-duties/{duty['id']}",
        json=duty_body(headcount=3) | {"version": duty["version"]},
    )

    actions = list(session.scalars(select(AuditEntry.action).order_by(AuditEntry.id)))
    assert [a for a in actions if "office" in a] == ["office_duty_created", "office_duty_changed"]


# Who may be put there


def test_a_manager_puts_people_on_a_duty_and_takes_them_off(
    session: Session, boss: TestClient, crew: dict[str, Employee]
) -> None:
    duty = make_duty(boss)

    first = put_person(boss, duty, crew, "dana")
    second = put_person(boss, duty, crew, "noa")
    removed = boss.delete(f"/office-duties/{duty['id']}/people/{crew['dana'].id}")

    assert [p["name"] for p in first.json()["people"]] == ["dana Levi"]
    assert len(second.json()["people"]) == 2
    assert [p["name"] for p in removed.json()["people"]] == ["noa Levi"]
    actions = [a for a in session.scalars(select(AuditEntry.action)) if a.startswith("office")]
    assert sorted(actions) == [
        "office_assigned",
        "office_assigned",
        "office_duty_created",
        "office_removed",
    ]


def test_removing_someone_who_is_not_there_is_not_found(
    boss: TestClient, crew: dict[str, Employee]
) -> None:
    duty = make_duty(boss)

    response = boss.delete(f"/office-duties/{duty['id']}/people/{crew['dana'].id}")

    assert code(response) == (404, "not_found")


def test_a_person_of_the_other_role_is_refused(boss: TestClient, crew: dict[str, Employee]) -> None:
    duty = make_duty(boss)
    technician_duty = make_duty(boss, job_role="technician", day=TUESDAY + timedelta(days=1))

    assert code(put_person(boss, duty, crew, "tal")) == (409, "office_wrong_role")
    assert code(put_person(boss, technician_duty, crew, "dana")) == (409, "office_wrong_role")
    assert put_person(boss, technician_duty, crew, "tal").status_code == 201


def test_a_deactivated_person_is_refused(
    session: Session, boss: TestClient, crew: dict[str, Employee]
) -> None:
    duty = make_duty(boss)
    dana = crew["dana"]
    dana_id, boss_id = dana.id, crew["boss"].id  # read first: a lazy load flushes half a change
    dana.deactivated_at = datetime(2027, 1, 1, tzinfo=LOCAL_ZONE)
    dana.deactivated_by_id = boss_id
    session.commit()

    response = boss.post(f"/office-duties/{duty['id']}/people", json={"employee_id": dana_id})

    assert code(response) == (409, "employee_deactivated")


def test_a_full_duty_and_a_repeated_person_are_refused(
    boss: TestClient, crew: dict[str, Employee]
) -> None:
    duty = make_duty(boss, headcount=1)
    assert put_person(boss, duty, crew, "dana").status_code == 201

    assert code(put_person(boss, duty, crew, "dana")) == (409, "office_already_on_duty")
    assert code(put_person(boss, duty, crew, "noa")) == (409, "office_duty_full")


def test_an_unknown_person_or_duty_is_not_found(boss: TestClient) -> None:
    duty = make_duty(boss)

    assert code(boss.post(f"/office-duties/{duty['id']}/people", json={"employee_id": 9999})) == (
        404,
        "not_found",
    )
    assert code(boss.post("/office-duties/9999/people", json={"employee_id": 1})) == (
        404,
        "not_found",
    )


# Never beside a shift or another duty


def test_office_work_overlapping_the_persons_shift_is_refused(
    boss: TestClient, crew: dict[str, Employee]
) -> None:
    shift = create(boss)
    slot = shift["positions"][1]
    boss.post(
        f"/shifts/{shift['id']}/positions/{slot['slot_id']}/person",
        json={"employee_id": crew["dana"].id},
    )
    duty = make_duty(boss)  # 09:00 to 18:00 over the 08:00 to 16:00 shift

    response = put_person(boss, duty, crew, "dana")

    assert code(response) == (409, "overlap")
    assert put_person(boss, duty, crew, "noa").status_code == 201


def test_a_shift_overlapping_the_persons_office_work_is_refused(
    boss: TestClient, crew: dict[str, Employee]
) -> None:
    duty = make_duty(boss)
    assert put_person(boss, duty, crew, "dana").status_code == 201
    shift = create(boss)

    response = boss.post(
        f"/shifts/{shift['id']}/positions/{shift['positions'][1]['slot_id']}/person",
        json={"employee_id": crew["dana"].id},
    )

    assert code(response) == (409, "overlap")


def test_back_to_back_with_a_shift_is_fine(boss: TestClient, crew: dict[str, Employee]) -> None:
    shift = create(boss)
    boss.post(
        f"/shifts/{shift['id']}/positions/{shift['positions'][1]['slot_id']}/person",
        json={"employee_id": crew["dana"].id},
    )
    duty = make_duty(boss, start=16, end=18)  # the shift ends at 16:00

    assert put_person(boss, duty, crew, "dana").status_code == 201


def test_two_duties_at_overlapping_hours_cannot_share_a_person(
    boss: TestClient, crew: dict[str, Employee]
) -> None:
    morning = make_duty(boss, start=9, end=13)
    overlapping = make_duty(boss, start=12, end=15)
    after = make_duty(boss, start=13, end=15)
    assert put_person(boss, morning, crew, "dana").status_code == 201

    assert code(put_person(boss, overlapping, crew, "dana")) == (409, "overlap")
    assert put_person(boss, after, crew, "dana").status_code == 201


def _duty_of(session: Session, boss: Employee) -> OfficeDuty:
    duty = office.create_duty(
        session,
        boss,
        office.Details(
            JobRole.OPERATOR, 1, None, TUESDAY.replace(hour=9), TUESDAY.replace(hour=18)
        ),
    )
    session.commit()
    return duty


def test_the_database_refuses_a_shift_written_over_office_work(
    session: Session, crew: dict[str, Employee]
) -> None:
    boss, dana = crew["boss"], crew["dana"]
    duty = _duty_of(session, boss)
    office.assign(session, boss, duty, dana)
    shift = make_shift(session, boss, TOOL_2C, TUESDAY.replace(hour=10))
    slot = slot_of(shift, position=2)
    session.commit()

    # A row written straight into the table, around the services.
    session.add(
        Assignment(
            shift_demand_id=shift.id,
            roster_slot_id=slot.id,
            employee_id=dana.id,
            job_role=slot.job_role,
            position=slot.position,
            start_at=shift.report_at,
            end_at=shift.end_at,
        )
    )
    with pytest.raises(IntegrityError, match="ex_office_shift_no_overlap"):
        session.flush()
    session.rollback()


def test_the_database_refuses_office_work_written_over_a_shift(
    session: Session, crew: dict[str, Employee]
) -> None:
    boss, dana = crew["boss"], crew["dana"]
    shift = make_shift(session, boss, TOOL_2C, TUESDAY.replace(hour=10))
    assignments.assign(session, boss, slot_of(shift, position=2), dana)
    duty = _duty_of(session, boss)

    session.add(
        OfficeAssignment(
            office_duty_id=duty.id,
            employee_id=dana.id,
            start_at=duty.start_at,
            end_at=duty.end_at,
        )
    )
    with pytest.raises(IntegrityError, match="ex_office_shift_no_overlap"):
        session.flush()
    session.rollback()


def test_a_change_of_hours_that_would_overlap_a_shift_is_refused(
    boss: TestClient, crew: dict[str, Employee]
) -> None:
    shift = create(boss)
    boss.post(
        f"/shifts/{shift['id']}/positions/{shift['positions'][1]['slot_id']}/person",
        json={"employee_id": crew["dana"].id},
    )
    duty = make_duty(boss, start=16, end=18)
    assert put_person(boss, duty, crew, "dana").status_code == 201

    response = boss.put(
        f"/office-duties/{duty['id']}",
        json=duty_body(start=15, end=18) | {"version": duty["version"]},
    )
    fine = boss.put(
        f"/office-duties/{duty['id']}",
        json=duty_body(start=17, end=19) | {"version": duty["version"]},
    )

    assert code(response) == (409, "overlap")
    assert fine.status_code == 200
    assert fine.json()["start_at"].startswith("2027-01-12T17:00")


# Constraints and absences warn


def test_a_constraint_warns_and_can_be_confirmed(
    session: Session, boss: TestClient, crew: dict[str, Employee]
) -> None:
    dana = crew["dana"]
    constraints.add_constraint(
        session,
        crew["boss"],
        employee_id=dana.id,
        start_at=TUESDAY.replace(hour=10),
        end_at=TUESDAY.replace(hour=11),
        reason="doctor",
    )
    session.commit()
    duty = make_duty(boss)

    warned = put_person(boss, duty, crew, "dana")
    confirmed = put_person(boss, duty, crew, "dana", confirm_unavailable=True)

    assert code(warned) == (409, "needs_confirmation")
    assert warned.json()["details"]["conflicts"][0]["kind"] == "constraint"
    assert confirmed.status_code == 201


# Changing and deleting


def test_the_number_cannot_drop_below_the_people_on_the_duty(
    boss: TestClient, crew: dict[str, Employee]
) -> None:
    duty = make_duty(boss)
    put_person(boss, duty, crew, "dana")
    put_person(boss, duty, crew, "noa")

    response = boss.put(
        f"/office-duties/{duty['id']}",
        json=duty_body(headcount=1) | {"version": duty["version"]},
    )

    assert code(response) == (409, "office_too_few_places")


def test_the_role_cannot_change_while_people_are_on_it(
    boss: TestClient, crew: dict[str, Employee]
) -> None:
    duty = make_duty(boss)
    put_person(boss, duty, crew, "dana")

    response = boss.put(
        f"/office-duties/{duty['id']}",
        json=duty_body(job_role="technician") | {"version": duty["version"]},
    )

    assert code(response) == (409, "office_duty_has_people")


def test_a_stale_change_or_delete_is_refused(boss: TestClient) -> None:
    duty = make_duty(boss)
    boss.put(
        f"/office-duties/{duty['id']}",
        json=duty_body(headcount=3) | {"version": duty["version"]},
    )

    stale_change = boss.put(
        f"/office-duties/{duty['id']}",
        json=duty_body(headcount=4) | {"version": duty["version"]},
    )
    stale_delete = boss.delete(f"/office-duties/{duty['id']}", params={"version": duty["version"]})

    assert code(stale_change) == (409, "stale_data")
    assert code(stale_delete) == (409, "stale_data")


def test_a_duty_is_deleted_only_when_nobody_is_on_it(
    boss: TestClient, crew: dict[str, Employee]
) -> None:
    duty = make_duty(boss)
    put_person(boss, duty, crew, "dana")
    current = boss.get("/weeks/2027-01-10/office-duties").json()[0]

    refused = boss.delete(f"/office-duties/{duty['id']}", params={"version": current["version"]})
    boss.delete(f"/office-duties/{duty['id']}/people/{crew['dana'].id}")
    current = boss.get("/weeks/2027-01-10/office-duties").json()[0]
    deleted = boss.delete(f"/office-duties/{duty['id']}", params={"version": current["version"]})

    assert code(refused) == (409, "office_duty_has_people")
    assert deleted.status_code == 204
    assert boss.get("/weeks/2027-01-10/office-duties").json() == []


# Workers


def test_a_worker_cannot_use_any_office_request(
    dana_client: TestClient, boss: TestClient, crew: dict[str, Employee]
) -> None:
    duty = make_duty(boss)

    responses = [
        dana_client.get("/weeks/2027-01-10/office-duties"),
        dana_client.post("/office-duties", json=duty_body()),
        dana_client.put(f"/office-duties/{duty['id']}", json=duty_body() | {"version": 1}),
        dana_client.delete(f"/office-duties/{duty['id']}", params={"version": 1}),
        dana_client.post(
            f"/office-duties/{duty['id']}/people", json={"employee_id": crew["dana"].id}
        ),
        dana_client.delete(f"/office-duties/{duty['id']}/people/{crew['dana'].id}"),
    ]

    assert [r.status_code for r in responses] == [403] * 6


# Two requests at the same moment


def test_one_person_asked_for_two_overlapping_duties_at_once_gets_one(
    boss: TestClient, crew: dict[str, Employee]
) -> None:
    first = make_duty(boss, start=9, end=13)
    second = make_duty(boss, start=12, end=15)
    clients = [new_client() for _ in range(2)]
    jobs = [(clients[0], first), (clients[1], second)]
    payload = {"employee_id": crew["dana"].id}
    try:
        for client in clients:
            assert log_in(client, "boss").status_code == 200
        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = sorted(
                pool.map(
                    lambda job: (
                        job[0]
                        .post(f"/office-duties/{job[1]['id']}/people", json=payload)
                        .status_code
                    ),
                    jobs,
                )
            )
    finally:
        for client in clients:
            client.close()

    assert statuses == [201, 409]


def test_two_people_asked_for_the_last_place_at_once_get_one_place(
    boss: TestClient, crew: dict[str, Employee]
) -> None:
    duty = make_duty(boss, headcount=1)
    clients = [new_client() for _ in range(2)]
    jobs = [(clients[0], crew["dana"].id), (clients[1], crew["noa"].id)]
    try:
        for client in clients:
            assert log_in(client, "boss").status_code == 200
        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = sorted(
                pool.map(
                    lambda job: (
                        job[0]
                        .post(f"/office-duties/{duty['id']}/people", json={"employee_id": job[1]})
                        .status_code
                    ),
                    jobs,
                )
            )
    finally:
        for client in clients:
            client.close()

    assert statuses == [201, 409]


# The automatic run leaves office people alone


def office_for(
    session: Session, boss: Employee, person: Employee, start: datetime, end: datetime
) -> None:
    duty = office.create_duty(session, boss, office.Details(JobRole.OPERATOR, 1, None, start, end))
    office.assign(session, boss, duty, person)
    session.commit()


def test_a_run_does_not_place_someone_on_a_shift_during_their_office_work(
    session: Session, set_now: Callable[[datetime], None]
) -> None:
    boss = add_person(
        session,
        "boss",
        permission_role=PermissionRole.MANAGER,
        is_operator=False,
        operator_2c=False,
    )
    dana = add_person(session, "dana", is_shift_manager=True)
    shift = add_shift(session, boss, start=MONDAY)
    office_for(session, boss, dana, MONDAY + timedelta(hours=2), MONDAY + timedelta(hours=6))

    scheduling.run_week(session, boss, WEEK, seed=1)

    assert (
        list(session.scalars(select(Assignment).where(Assignment.shift_demand_id == shift.id)))
        == []
    )


def test_a_run_keeps_twelve_hours_of_rest_after_office_work(
    session: Session, set_now: Callable[[datetime], None]
) -> None:
    boss = add_person(
        session,
        "boss",
        permission_role=PermissionRole.MANAGER,
        is_operator=False,
        operator_2c=False,
    )
    dana = add_person(session, "dana", is_shift_manager=True)
    noa = add_person(session, "noa")
    # Office work ends at 18:00 on Sunday; the shift reports at 04:00 on Monday: 10 hours.
    sunday = datetime(2027, 1, 10, tzinfo=LOCAL_ZONE)
    office_for(session, boss, noa, sunday.replace(hour=9), sunday.replace(hour=18))
    shift = add_shift(session, boss, start=MONDAY.replace(hour=4), operators=2)

    scheduling.run_week(session, boss, WEEK, seed=1)

    placed = {a.employee_id for a in session.scalars(select(Assignment))}
    assert placed == {dana.id}
    assert shift.id


def test_office_work_does_not_use_up_the_number_of_shifts_asked_for(
    session: Session, set_now: Callable[[datetime], None]
) -> None:
    # D39: only shifts count toward the number a worker asked for.
    boss = add_person(
        session,
        "boss",
        permission_role=PermissionRole.MANAGER,
        is_operator=False,
        operator_2c=False,
    )
    dana = add_person(session, "dana", is_shift_manager=True)
    sunday = datetime(2027, 1, 10, tzinfo=LOCAL_ZONE)
    office_for(session, boss, dana, sunday.replace(hour=9), sunday.replace(hour=15))
    shift = add_shift(session, boss, start=MONDAY.replace(hour=8) + timedelta(days=1))

    scheduling.run_week(session, boss, WEEK, seed=1)

    placed = {a.employee_id for a in session.scalars(select(Assignment))}
    assert placed == {dana.id}
    assert shift.id
    assert session.scalar(select(OfficeDuty.id)) is not None
