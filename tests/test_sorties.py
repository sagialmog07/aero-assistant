"""Sortie records: any worker writes, changes, deletes and reads them (D36)."""

from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.local_time import LOCAL_ZONE
from app.models import Aircraft, Employee, JobRole, PermissionRole, ShiftDemand, Sortie
from app.services.rostering import assignments, shifts
from tests.factories import TOOL_2C
from tests.test_missions import EVERYTHING, HOUR, REPORT, make_shift, slot_of
from tests.test_users_api import log_in, new_client, new_user

NOW = REPORT + 3 * HOUR  # in the middle of the shift (report 08:00, end 16:00)


@pytest.fixture
def crew(session: Session, set_now: Callable[[datetime], None]) -> dict[str, Any]:
    """A manager, two operators (one a shift manager), a technician, a shift and an aircraft."""
    set_now(NOW)
    boss = new_user(session, "boss", permission_role=PermissionRole.MANAGER)
    lead = new_user(session, "lead", operator_2c=True, is_shift_manager=True)
    pilot = new_user(session, "pilot", operator_2c=True)
    fixer = new_user(session, "fixer", is_operator=False, is_technician=True, technician_2c=True)
    people = {
        name: session.get_one(Employee, account.employee_id)
        for name, account in {"boss": boss, "lead": lead, "pilot": pilot, "fixer": fixer}.items()
    }
    shift = make_shift(session, people["boss"], TOOL_2C)
    assignments.assign(session, people["boss"], slot_of(shift), people["lead"])
    assignments.assign(session, people["boss"], slot_of(shift, position=2), people["pilot"])
    assignments.assign(
        session, people["boss"], slot_of(shift, JobRole.TECHNICIAN, 2), people["fixer"]
    )
    aircraft = Aircraft(tool_id=TOOL_2C, tail_number="4X-AAA")
    session.add(aircraft)
    session.commit()
    return {**people, "shift": shift, "aircraft": aircraft}


def client_for(name: str) -> Iterator[TestClient]:
    with new_client() as client:
        assert log_in(client, name).status_code == 200
        yield client


@pytest.fixture
def pilot(crew: dict[str, Any]) -> Iterator[TestClient]:
    yield from client_for("pilot")


@pytest.fixture
def fixer(crew: dict[str, Any]) -> Iterator[TestClient]:
    yield from client_for("fixer")


def body(crew: dict[str, Any], **changes: Any) -> dict[str, Any]:
    start = REPORT + 2 * HOUR
    fields: dict[str, Any] = {
        "shift_id": crew["shift"].id,
        "aircraft_id": crew["aircraft"].id,
        "manager_id": crew["lead"].id,
        "operator_id": crew["pilot"].id,
        "technician_id": None,
        "takeoff_by_id": crew["pilot"].id,
        "landing_by_id": crew["pilot"].id,
        "payload_type": "EO",
        "payload_serial": "P-1",
        "takeoff_at": start.isoformat(),
        "landing_at": (start + 2 * HOUR).isoformat(),
        "gcs_serial": "G-7",
        "antenna_type": "MR",
        "antenna_serial": "A-3",
    }
    return fields | changes


def made(response: Response) -> dict[str, Any]:
    assert response.status_code in (200, 201), response.json()
    result: dict[str, Any] = response.json()
    return result


def code(response: Response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


def at(hours: float) -> str:
    return (REPORT + timedelta(hours=hours)).isoformat()


# Writing and reading


def test_a_worker_writes_and_everyone_reads(crew: dict[str, Any], pilot: TestClient) -> None:
    created = made(pilot.post("/sorties", json=body(crew)))

    assert created["tail_number"] == "4X-AAA"
    assert created["minutes"] == 120
    assert created["operator_name"] == "pilot Levi"
    assert created["takeoff_by_name"] == "pilot Levi"
    with new_client() as other:
        assert log_in(other, "fixer").status_code == 200
        listed = other.get("/sorties", params={"shift_id": crew["shift"].id}).json()
    assert [item["id"] for item in listed["items"]] == [created["id"]]
    assert (listed["total"], listed["total_minutes"]) == (1, 120)


def test_a_technician_writes_with_the_operator_field_empty(
    crew: dict[str, Any], fixer: TestClient
) -> None:
    created = made(
        fixer.post("/sorties", json=body(crew, operator_id=None, technician_id=crew["fixer"].id))
    )

    assert (created["operator_id"], created["technician_name"]) == (None, "fixer Levi")


def test_the_list_filters_pages_and_totals_all_matching_flights(
    session: Session, crew: dict[str, Any], pilot: TestClient
) -> None:
    other = Aircraft(tool_id=TOOL_2C, tail_number="4X-BBB")
    session.add(other)
    session.commit()
    for index in range(3):
        made(
            pilot.post(
                "/sorties", json=body(crew, takeoff_at=at(index * 3), landing_at=at(index * 3 + 1))
            )
        )
    made(
        pilot.post(
            "/sorties",
            json=body(crew, aircraft_id=other.id, takeoff_at=at(0), landing_at=at(2)),
        )
    )

    one = pilot.get("/sorties", params={"aircraft_id": crew["aircraft"].id, "limit": 2}).json()
    rest = pilot.get(
        "/sorties", params={"aircraft_id": crew["aircraft"].id, "limit": 2, "offset": 2}
    ).json()

    assert (len(one["items"]), one["total"], one["total_minutes"]) == (2, 3, 180)
    assert len(rest["items"]) == 1
    # Newest takeoff first.
    assert one["items"][0]["takeoff_at"] > one["items"][1]["takeoff_at"]
    assert pilot.get("/sorties").json()["total"] == 4


# What is refused


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"landing_at": at(2)}, (422, "sortie_times")),  # takeoff is at 10:00; landing at 10:00
        ({"landing_at": at(1)}, (422, "sortie_times")),
        ({"landing_at": at(2 + 25)}, (422, "sortie_times")),
        ({"operator_id": None, "technician_id": None}, (422, "sortie_needs_a_crew_member")),
        ({"antenna_type": "XR"}, (422, "invalid_input")),
        ({"payload_type": " "}, (422, "invalid_input")),
        ({"gcs_serial": "x" * 41}, (422, "invalid_input")),
        ({"antenna_serial": ""}, (422, "invalid_input")),
        ({"shift_id": 9999}, (404, "not_found")),
        ({"aircraft_id": 9999}, (404, "not_found")),
        ({"takeoff_at": "2027-01-05T10:00:00"}, (422, "invalid_input")),  # no time zone
        ({"colour": "red"}, (422, "invalid_input")),
    ],
)
def test_bad_records_are_refused(
    crew: dict[str, Any],
    pilot: TestClient,
    changes: dict[str, Any],
    expected: tuple[int, str],
) -> None:
    assert code(pilot.post("/sorties", json=body(crew, **changes))) == expected
    assert pilot.get("/sorties").json()["total"] == 0


def test_a_24_hour_flight_is_the_longest(crew: dict[str, Any], pilot: TestClient) -> None:
    made(pilot.post("/sorties", json=body(crew, landing_at=at(2 + 24))))


def test_text_of_exactly_40_characters_is_kept(crew: dict[str, Any], pilot: TestClient) -> None:
    assert (
        made(pilot.post("/sorties", json=body(crew, gcs_serial="x" * 40)))["gcs_serial"] == "x" * 40
    )


def test_a_cancelled_shift_cannot_get_a_record(
    session: Session, crew: dict[str, Any], pilot: TestClient
) -> None:
    shifts.cancel_shift(
        session, crew["boss"], crew["shift"], shifts.CancelLabel.CANCELLED, "weather"
    )
    session.commit()

    assert code(pilot.post("/sorties", json=body(crew))) == (409, "sortie_shift_cancelled")


@pytest.mark.parametrize(
    "who",
    [
        {"manager_id": "pilot"},  # not a shift manager
        {"operator_id": "fixer"},  # a technician, not an operator
        {"technician_id": "pilot"},  # an operator, not a technician
        {"takeoff_by_id": "fixer"},
        {"landing_by_id": "fixer"},
        {"manager_id": "nobody"},
    ],
)
def test_a_person_must_hold_the_role_they_are_given(
    crew: dict[str, Any], pilot: TestClient, who: dict[str, str]
) -> None:
    changes = {key: 99_999 if name == "nobody" else crew[name].id for key, name in who.items()}

    assert code(pilot.post("/sorties", json=body(crew, **changes))) == (422, "sortie_person_role")


def test_a_person_who_has_left_cannot_be_chosen(
    session: Session, crew: dict[str, Any], fixer: TestClient
) -> None:
    boss_id = crew["boss"].id  # read first: a lazy load would flush half the change
    crew["pilot"].deactivated_at = NOW
    crew["pilot"].deactivated_by_id = boss_id
    session.commit()

    assert code(fixer.post("/sorties", json=body(crew))) == (422, "sortie_person_role")


def test_a_retired_aircraft_is_refused_for_a_new_record_but_not_for_an_old_one(
    session: Session, crew: dict[str, Any], pilot: TestClient
) -> None:
    created = made(pilot.post("/sorties", json=body(crew)))
    boss_id = crew["boss"].id
    crew["aircraft"].retired_at = NOW
    crew["aircraft"].retired_by_id = boss_id
    session.commit()

    assert code(pilot.post("/sorties", json=body(crew, takeoff_at=at(5), landing_at=at(6)))) == (
        409,
        "aircraft_retired",
    )
    # The same aircraft stays on a record that already has it.
    changed = made(
        pilot.put(
            f"/sorties/{created['id']}",
            json=body(crew, payload_type="IR", version=created["version"]),
        )
    )
    assert (changed["payload_type"], changed["tail_number"]) == ("IR", "4X-AAA")


# One aircraft cannot fly twice at once


def test_one_aircraft_cannot_be_in_two_flights_at_the_same_time(
    crew: dict[str, Any], pilot: TestClient
) -> None:
    made(pilot.post("/sorties", json=body(crew, takeoff_at=at(2), landing_at=at(4))))

    overlapping = pilot.post("/sorties", json=body(crew, takeoff_at=at(3), landing_at=at(5)))

    assert code(overlapping) == (409, "sortie_aircraft_busy")
    # Back to back is fine: landing at 4 and takeoff at 4.
    made(pilot.post("/sorties", json=body(crew, takeoff_at=at(4), landing_at=at(5))))


def test_another_aircraft_may_fly_at_the_same_time(
    session: Session, crew: dict[str, Any], pilot: TestClient
) -> None:
    other = Aircraft(tool_id=TOOL_2C, tail_number="4X-BBB")
    session.add(other)
    session.commit()
    made(pilot.post("/sorties", json=body(crew)))

    made(pilot.post("/sorties", json=body(crew, aircraft_id=other.id)))


def test_two_writers_saving_one_flight_at_once_make_one_record(crew: dict[str, Any]) -> None:
    # Signed in first: this test is about the saves, not about simultaneous logins.
    clients = [new_client() for _ in range(4)]
    payload = body(crew)  # read with the test's session before the threads start
    try:
        for client in clients:
            assert log_in(client, "pilot").status_code == 200
        with ThreadPoolExecutor(max_workers=4) as pool:
            statuses = sorted(
                pool.map(lambda client: client.post("/sorties", json=payload).status_code, clients)
            )
    finally:
        for client in clients:
            client.close()

    assert statuses == [201, 409, 409, 409]


# Changing and deleting


def test_a_record_is_changed_and_a_stale_change_is_refused(
    crew: dict[str, Any], pilot: TestClient
) -> None:
    created = made(pilot.post("/sorties", json=body(crew)))
    changed = made(
        pilot.put(
            f"/sorties/{created['id']}",
            json=body(crew, antenna_type="LR", version=created["version"]),
        )
    )

    stale = pilot.put(
        f"/sorties/{created['id']}",
        json=body(crew, antenna_type="MR", version=created["version"]),
    )

    assert changed["antenna_type"] == "LR"
    assert code(stale) == (409, "stale_data")
    assert pilot.get("/sorties").json()["items"][0]["antenna_type"] == "LR"


def test_a_change_may_not_overlap_another_flight_of_the_aircraft(
    crew: dict[str, Any], pilot: TestClient
) -> None:
    made(pilot.post("/sorties", json=body(crew, takeoff_at=at(2), landing_at=at(4))))
    later = made(pilot.post("/sorties", json=body(crew, takeoff_at=at(5), landing_at=at(6))))

    moved = pilot.put(
        f"/sorties/{later['id']}",
        json=body(crew, takeoff_at=at(3), landing_at=at(6), version=later["version"]),
    )

    assert code(moved) == (409, "sortie_aircraft_busy")


def test_a_person_who_left_may_stay_on_a_record_that_is_corrected(
    session: Session, crew: dict[str, Any], pilot: TestClient, fixer: TestClient
) -> None:
    created = made(pilot.post("/sorties", json=body(crew)))
    boss_id = crew["boss"].id
    crew["pilot"].deactivated_at = NOW
    crew["pilot"].deactivated_by_id = boss_id
    session.commit()

    corrected = fixer.put(
        f"/sorties/{created['id']}",
        json=body(crew, gcs_serial="G-8", version=created["version"]),
    )

    assert made(corrected)["gcs_serial"] == "G-8"


def test_any_worker_deletes_a_record(crew: dict[str, Any], pilot: TestClient) -> None:
    created = made(pilot.post("/sorties", json=body(crew)))

    with new_client() as other:
        assert log_in(other, "fixer").status_code == 200
        assert other.delete(f"/sorties/{created['id']}").status_code == 204

    assert pilot.get("/sorties").json()["total"] == 0
    assert code(pilot.delete(f"/sorties/{created['id']}")) == (404, "not_found")


def test_an_unknown_record_is_not_found(crew: dict[str, Any], pilot: TestClient) -> None:
    assert code(pilot.put("/sorties/999", json=body(crew, version=1))) == (404, "not_found")


# The form's starting values


def test_defaults_are_the_shift_the_person_is_on_its_manager_and_themselves(
    crew: dict[str, Any], pilot: TestClient
) -> None:
    found = made(pilot.get("/sorties/defaults"))

    assert found == {
        "shift_id": crew["shift"].id,
        "manager_id": crew["lead"].id,
        "operator_id": crew["pilot"].id,
        "technician_id": None,
    }


def test_a_technician_is_put_in_the_technician_field(
    crew: dict[str, Any], fixer: TestClient
) -> None:
    found = made(fixer.get("/sorties/defaults"))

    assert (found["operator_id"], found["technician_id"]) == (None, crew["fixer"].id)


def test_another_shift_number_loads_its_own_manager(
    session: Session, crew: dict[str, Any], pilot: TestClient
) -> None:
    other = make_shift(session, crew["boss"], TOOL_2C, REPORT + timedelta(days=1))
    assignments.assign(session, crew["boss"], slot_of(other), crew["lead"])
    session.commit()

    found = made(pilot.get("/sorties/defaults", params={"shift_id": other.id}))

    assert (found["shift_id"], found["manager_id"]) == (other.id, crew["lead"].id)
    assert found["operator_id"] == crew["pilot"].id


def test_a_shift_across_midnight_is_current_after_midnight(
    session: Session, crew: dict[str, Any], set_now: Callable[[datetime], None], pilot: TestClient
) -> None:
    night = make_shift(session, crew["boss"], TOOL_2C, REPORT + timedelta(days=2, hours=14))
    assignments.assign(session, crew["boss"], slot_of(night, position=2), crew["pilot"])
    session.commit()
    # 01:00 the next day, inside the shift that began at 22:00.
    set_now(REPORT + timedelta(days=3, hours=1))

    assert made(pilot.get("/sorties/defaults"))["shift_id"] == night.id


def test_with_no_shift_now_it_is_the_one_just_finished_and_then_nothing(
    session: Session, crew: dict[str, Any], set_now: Callable[[datetime], None], pilot: TestClient
) -> None:
    set_now(REPORT + timedelta(days=1))
    assert made(pilot.get("/sorties/defaults"))["shift_id"] == crew["shift"].id

    set_now(REPORT - timedelta(days=30))
    nothing = made(pilot.get("/sorties/defaults"))
    assert (nothing["shift_id"], nothing["manager_id"]) == (None, None)
    assert nothing["operator_id"] == crew["pilot"].id


def test_a_shift_in_progress_is_used_when_the_person_is_not_on_it(
    session: Session, crew: dict[str, Any], set_now: Callable[[datetime], None]
) -> None:
    extra = new_user(session, "extra", operator_2c=True)
    del extra
    with new_client() as client:
        assert log_in(client, "extra").status_code == 200
        assert made(client.get("/sorties/defaults"))["shift_id"] == crew["shift"].id


def test_a_person_with_both_roles_follows_the_role_they_hold_in_the_shift(
    session: Session, crew: dict[str, Any]
) -> None:
    both = new_user(session, "both", **EVERYTHING)
    person = session.get_one(Employee, both.employee_id)
    assignments.assign(session, crew["boss"], slot_of(crew["shift"], JobRole.TECHNICIAN, 1), person)
    session.commit()

    with new_client() as client:
        assert log_in(client, "both").status_code == 200
        found = made(client.get("/sorties/defaults"))

    assert (found["operator_id"], found["technician_id"]) == (None, person.id)


def test_the_people_list_has_names_and_roles_only_and_leaves_out_who_left(
    session: Session, crew: dict[str, Any], pilot: TestClient
) -> None:
    boss_id = crew["boss"].id
    crew["fixer"].deactivated_at = NOW
    crew["fixer"].deactivated_by_id = boss_id
    session.commit()

    people = pilot.get("/sorties/people").json()

    assert {person["name"] for person in people} >= {"lead Levi", "pilot Levi"}
    assert "fixer Levi" not in {person["name"] for person in people}
    assert set(people[0]) == {"id", "name", "is_operator", "is_technician", "is_shift_manager"}


# Access and the database's own rules


def test_nobody_logged_out_reaches_sorties() -> None:
    with new_client() as client:
        for method, path in [
            ("GET", "/sorties"),
            ("GET", "/sorties/defaults"),
            ("GET", "/sorties/people"),
            ("POST", "/sorties"),
            ("PUT", "/sorties/1"),
            ("DELETE", "/sorties/1"),
        ]:
            assert client.request(method, path).status_code == 401, (method, path)


def insert_sortie(crew: dict[str, Any], takeoff: str, landing: str, **changes: str) -> Any:
    """A raw insert, to see what the database refuses by itself."""
    values = {
        "gcs_serial": "g",
        "antenna_type": "MR",
        **changes,
    }
    return text(
        "INSERT INTO sortie (shift_demand_id, aircraft_id, operator_id, payload_type, "
        "payload_serial, takeoff_at, landing_at, gcs_serial, antenna_type, antenna_serial, "
        "created_by_id, version) VALUES "
        "(:shift, :aircraft, :pilot, 'p', 's', :takeoff, :landing, :gcs, :antenna, 'a', :boss, 1)"
    ).bindparams(
        shift=crew["shift"].id,
        aircraft=crew["aircraft"].id,
        pilot=crew["pilot"].id,
        boss=crew["boss"].id,
        takeoff=datetime.fromisoformat(takeoff),
        landing=datetime.fromisoformat(landing),
        gcs=values["gcs_serial"],
        antenna=values["antenna_type"],
    )


def test_the_database_refuses_what_the_service_would(
    session: Session, crew: dict[str, Any]
) -> None:
    ten, eleven = "2027-01-05T10:00+02:00", "2027-01-05T11:00+02:00"
    for statement in [
        insert_sortie(crew, ten, ten),  # no time in the air
        insert_sortie(crew, ten, "2027-01-06T11:00+02:00"),  # over 24 hours
        insert_sortie(crew, ten, eleven, antenna_type="ZZ"),
        insert_sortie(crew, ten, eleven, gcs_serial=" "),
    ]:
        with pytest.raises(IntegrityError):
            session.execute(statement)
        session.rollback()
    assert not session.scalars(select(Sortie)).all()


def test_the_database_wants_a_crew_member_on_every_record(
    session: Session, crew: dict[str, Any]
) -> None:
    with pytest.raises(IntegrityError):
        session.execute(
            text(
                "INSERT INTO sortie (shift_demand_id, aircraft_id, payload_type, payload_serial, "
                "takeoff_at, landing_at, gcs_serial, antenna_type, antenna_serial, created_by_id, "
                f"version) VALUES ({crew['shift'].id}, {crew['aircraft'].id}, 'p', 's', "
                "'2027-01-05 10:00+02', '2027-01-05 11:00+02', 'g', 'MR', 'a', "
                f"{crew['boss'].id}, 1)"
            )
        )
    session.rollback()


def test_a_shift_with_flights_cannot_be_deleted_by_accident(
    session: Session, crew: dict[str, Any], pilot: TestClient
) -> None:
    made(pilot.post("/sorties", json=body(crew)))
    shift = session.get_one(ShiftDemand, crew["shift"].id)

    with pytest.raises(IntegrityError):
        session.execute(text(f"DELETE FROM shift_demand WHERE id = {shift.id}"))
    session.rollback()


_ = (LOCAL_ZONE, PermissionRole)


# The aircraft's logbook: four flights a page, oldest first


def fly(client: TestClient, crew: dict[str, Any], start: float, hours: float = 1) -> None:
    made(
        client.post("/sorties", json=body(crew, takeoff_at=at(start), landing_at=at(start + hours)))
    )


def book(client: TestClient, crew: dict[str, Any], **query: int) -> dict[str, Any]:
    return made(client.get(f"/aircraft/{crew['aircraft'].id}/logbook", params=query))


def test_an_aircraft_with_no_flights_has_one_empty_page(
    crew: dict[str, Any], pilot: TestClient
) -> None:
    found = book(pilot, crew)

    assert (found["page"], found["pages"], found["flights"]) == (1, 1, [])
    assert (found["page_minutes"], found["accumulated_minutes"]) == (0, 0)
    assert found["aircraft"]["tail_number"] == "4X-AAA"


def test_four_flights_fill_exactly_one_page(crew: dict[str, Any], pilot: TestClient) -> None:
    for index in range(4):
        fly(pilot, crew, index * 2)

    found = book(pilot, crew)

    assert (found["page"], found["pages"], len(found["flights"])) == (1, 1, 4)
    assert found["page_minutes"] == found["accumulated_minutes"] == 240


def test_the_fifth_flight_starts_a_second_page_and_the_newest_opens_first(
    crew: dict[str, Any], pilot: TestClient
) -> None:
    for index in range(5):
        fly(pilot, crew, index * 6, hours=index + 1)  # 1, 2, 3, 4 and 5 hours

    newest = book(pilot, crew)
    first = book(pilot, crew, page=1)

    assert (newest["page"], newest["pages"]) == (2, 2)
    assert [f["minutes"] for f in newest["flights"]] == [300]
    assert (newest["page_minutes"], newest["accumulated_minutes"]) == (300, 300 + 600)
    assert [f["minutes"] for f in first["flights"]] == [60, 120, 180, 240]
    assert (first["page_minutes"], first["accumulated_minutes"]) == (600, 600)


def test_flights_are_oldest_first_whatever_the_order_they_were_written(
    crew: dict[str, Any], pilot: TestClient
) -> None:
    fly(pilot, crew, 6)
    fly(pilot, crew, 2)
    fly(pilot, crew, 4)

    flights = book(pilot, crew)["flights"]

    assert [f["takeoff_at"] for f in flights] == sorted(f["takeoff_at"] for f in flights)


def test_a_page_past_the_end_is_the_newest_and_a_bad_page_is_refused(
    crew: dict[str, Any], pilot: TestClient
) -> None:
    fly(pilot, crew, 2)

    assert book(pilot, crew, page=9)["page"] == 1
    assert code(pilot.get(f"/aircraft/{crew['aircraft'].id}/logbook", params={"page": 0})) == (
        422,
        "invalid_input",
    )


def test_the_logbook_shows_the_site_and_the_crew_of_each_flight(
    crew: dict[str, Any], pilot: TestClient
) -> None:
    fly(pilot, crew, 2)

    flight = book(pilot, crew)["flights"][0]

    assert flight["site"] == "base"
    assert (flight["manager_name"], flight["operator_name"]) == ("lead Levi", "pilot Levi")
    assert flight["technician_name"] is None
    assert (flight["payload_type"], flight["payload_serial"]) == ("EO", "P-1")
    assert (flight["gcs_serial"], flight["antenna_type"], flight["antenna_serial"]) == (
        "G-7",
        "MR",
        "A-3",
    )


def test_another_aircrafts_flights_stay_out_of_the_book(
    session: Session, crew: dict[str, Any], pilot: TestClient
) -> None:
    other = Aircraft(tool_id=TOOL_2C, tail_number="4X-BBB")
    session.add(other)
    session.commit()
    fly(pilot, crew, 2)
    made(pilot.post("/sorties", json=body(crew, aircraft_id=other.id)))

    assert len(book(pilot, crew)["flights"]) == 1


def test_an_unknown_aircraft_has_no_logbook_and_a_logged_out_person_cannot_read_it(
    crew: dict[str, Any], pilot: TestClient
) -> None:
    assert code(pilot.get("/aircraft/9999/logbook")) == (404, "not_found")
    with new_client() as stranger:
        assert stranger.get(f"/aircraft/{crew['aircraft'].id}/logbook").status_code == 401


def test_every_flight_is_in_the_logbook_of_its_aircraft_and_moves_with_it(
    session: Session, crew: dict[str, Any], pilot: TestClient
) -> None:
    other = Aircraft(tool_id=TOOL_2C, tail_number="4X-BBB")
    session.add(other)
    session.commit()
    created = made(pilot.post("/sorties", json=body(crew)))

    first = book(pilot, crew)
    assert [flight["id"] for flight in first["flights"]] == [created["id"]]

    # Correcting the aircraft moves the flight to the other book.
    made(
        pilot.put(
            f"/sorties/{created['id']}",
            json=body(crew, aircraft_id=other.id, version=created["version"]),
        )
    )
    assert book(pilot, crew)["flights"] == []
    moved = made(pilot.get(f"/aircraft/{other.id}/logbook"))
    assert [flight["id"] for flight in moved["flights"]] == [created["id"]]

    # Deleting it takes it out of the book.
    assert pilot.delete(f"/sorties/{created['id']}").status_code == 204
    assert made(pilot.get(f"/aircraft/{other.id}/logbook"))["flights"] == []


def test_one_record_is_read_in_full_and_an_unknown_one_is_not_found(
    crew: dict[str, Any], pilot: TestClient
) -> None:
    created = made(pilot.post("/sorties", json=body(crew)))

    found = made(pilot.get(f"/sorties/{created['id']}"))

    assert (found["id"], found["version"], found["aircraft_id"]) == (
        created["id"],
        created["version"],
        crew["aircraft"].id,
    )
    assert code(pilot.get("/sorties/9999")) == (404, "not_found")
