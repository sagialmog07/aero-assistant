"""Client shifts through the API: create, the week's list, cancel and delete."""

from collections.abc import Callable, Iterator
from datetime import date, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.local_time import LOCAL_ZONE
from app.models import (
    Assignment,
    AuditEntry,
    CancelledAssignment,
    Employee,
    JobRole,
    JointMission,
    PermissionRole,
    RosterPublicationVersion,
    ShiftDemand,
    Tool,
    Vehicle,
    VehicleLicense,
)
from app.services import vehicles
from app.services.planning import publication, shortfalls
from app.services.rostering import assignments, missions, shift_types, shifts
from tests.factories import CANCEL_BODY, SHIFT_CAR_ID, TOOL_2C, TOOL_3B, make_employee
from tests.test_missions import EVERYTHING, make_shift, slot_of
from tests.test_users_api import NEW_SHIFT, log_in, new_client, new_user

pytestmark = pytest.mark.usefixtures("shift_car")

WEEK = date(2027, 1, 10)
REPORT = datetime(2027, 1, 12, 8, 0, tzinfo=LOCAL_ZONE)  # NEW_SHIFT's report time


@pytest.fixture
def boss(session: Session) -> Employee:
    account = new_user(session, "boss", permission_role=PermissionRole.MANAGER)
    return session.get_one(Employee, account.employee_id)


@pytest.fixture
def office(boss: Employee, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("COOKIE_SECURE", "true")
    with new_client() as client:
        assert log_in(client, "boss").status_code == 200
        yield client


def person(session: Session, name: str) -> Employee:
    employee = make_employee(first_name=name, work_email=f"{name}@example.com", **EVERYTHING)
    session.add(employee)
    session.commit()
    return employee


def create(office: TestClient, **overrides: Any) -> dict[str, Any]:
    response = office.post("/shifts", json=NEW_SHIFT | overrides)
    assert response.status_code == 201, response.json()
    created: dict[str, Any] = response.json()
    return created


def roles(shift: dict[str, Any]) -> list[tuple[str, int]]:
    return [(p["job_role"], p["position"]) for p in shift["positions"]]


# Creating


def test_a_manager_creates_a_shift_by_hand(office: TestClient) -> None:
    shift = create(office)

    assert roles(shift) == [("operator", 1), ("operator", 2), ("technician", 1), ("technician", 2)]
    assert all(p["missing"] and p["person"] is None for p in shift["positions"])
    assert [(v["vehicle_id"], v["note"]) for v in shift["vehicles"]] == [(SHIFT_CAR_ID, None)]
    assert (shift["project_number"], shift["notes"]) == (None, None)
    assert shift["report_at"] == "2027-01-12T08:00:00+02:00"
    assert (shift["cancellation"], shift["shift_type_id"]) == (None, None)


def test_a_shift_from_a_type_may_override_it(
    session: Session, office: TestClient, boss: Employee
) -> None:
    netz = shift_types.create_type(
        session,
        boss,
        name="netz",
        tool=session.get_one(Tool, TOOL_3B),
        operators_required=3,
        technicians_required=2,
    )
    session.commit()
    body = {k: v for k, v in NEW_SHIFT.items() if k not in {"tool_id", "operators", "technicians"}}

    response = office.post("/shifts", json=body | {"shift_type_id": netz.id, "technicians": 1})
    shift = response.json()

    assert response.status_code == 201
    assert (shift["tool_id"], shift["shift_type_id"]) == (TOOL_3B, netz.id)
    assert roles(shift) == [("operator", 1), ("operator", 2), ("operator", 3), ("technician", 1)]


def test_without_a_type_tool_and_crew_are_required(office: TestClient) -> None:
    body = {k: v for k, v in NEW_SHIFT.items() if k != "operators"}

    response = office.post("/shifts", json=body)

    assert (response.status_code, response.json()) == (
        422,
        {"code": "tool_and_crew_required"},
    )


@pytest.mark.parametrize(
    "overrides",
    [
        {"takeoff_at": "2027-01-12T07:00:00+02:00"},  # before the report time
        {"end_at": "2027-01-12T13:00:00+02:00"},  # before landing
        {"report_at": "2027-01-12T08:00:00"},  # no time zone
        {"location": " "},
        {"operators": 0},  # every shift needs a shift manager
        {"vehicles": [{}]},
        {"vehicles": []},  # a shift goes out with a specific vehicle
        {"vehicles": [{"license_required": "regular"}]},
        {"vehicles": [{"vehicle_id": SHIFT_CAR_ID, "note": "x" * 201}]},
        {"project_number": "1" * 21},
        {"notes": "x" * 301},
        {"sequence_type": "sea"},
        {"sequence_type": None},
        {"vehicles": [{"vehicle_id": 1, "license_required": "c1"}]},
    ],
)
def test_bad_shifts_are_refused(office: TestClient, overrides: dict[str, Any]) -> None:
    response = office.post("/shifts", json=NEW_SHIFT | overrides)

    assert (response.status_code, response.json()["code"]) == (422, "invalid_input")


def test_a_shift_may_cross_midnight(office: TestClient) -> None:
    night = {
        "report_at": "2027-01-12T22:00:00+02:00",
        "takeoff_at": "2027-01-12T23:00:00+02:00",
        "landing_at": "2027-01-13T04:00:00+02:00",
        "end_at": "2027-01-13T06:00:00+02:00",
    }

    shift = create(office, **night)

    assert shift["end_at"] == "2027-01-13T06:00:00+02:00"


@pytest.fixture
def dmax(session: Session, boss: Employee) -> Vehicle:
    vehicle = vehicles.create_vehicle(
        session,
        boss,
        name="D-Max 334",
        plate_number="12-345-67",
        license_required=VehicleLicense.C1,
        km=1000,
    )
    session.commit()
    return vehicle


def test_vehicles_may_be_chosen_when_creating(office: TestClient, dmax: Vehicle) -> None:
    shift = create(
        office,
        vehicles=[
            {"vehicle_id": dmax.id, "note": " connect the trailer "},
            {"vehicle_id": SHIFT_CAR_ID, "note": "  "},
        ],
    )

    assert [(v["vehicle_name"], v["note"]) for v in shift["vehicles"]] == [
        ("D-Max 334", "connect the trailer"),
        ("shift car", None),
    ]


def test_a_shift_keeps_its_project_number_and_notes(office: TestClient) -> None:
    shift = create(office, project_number=" 277 ", notes="sign for the equipment")

    assert (shift["project_number"], shift["notes"]) == ("277", "sign for the equipment")


@pytest.mark.parametrize(("sent", "saved"), [({}, "air"), ({"sequence_type": "ground"}, "ground")])
def test_a_shift_is_an_air_sequence_unless_said_otherwise(
    office: TestClient, sent: dict[str, str], saved: str
) -> None:
    assert create(office, **sent)["sequence_type"] == saved


def test_the_same_vehicle_twice_is_refused(office: TestClient, dmax: Vehicle) -> None:
    body = NEW_SHIFT | {"vehicles": [{"vehicle_id": dmax.id}, {"vehicle_id": dmax.id}]}

    assert office.post("/shifts", json=body).json() == {"code": "vehicle_twice"}


@pytest.mark.parametrize("overrides", [{"shift_type_id": 999}, {"vehicles": [{"vehicle_id": 999}]}])
def test_an_unknown_type_or_vehicle_is_not_found(
    office: TestClient, overrides: dict[str, Any]
) -> None:
    response = office.post("/shifts", json=NEW_SHIFT | overrides)

    assert (response.status_code, response.json()) == (404, {"code": "not_found"})


# The week's list


def test_the_week_lists_its_shifts_with_people_and_missing_positions(
    session: Session, office: TestClient, boss: Employee
) -> None:
    later = create(office)
    earlier = create(
        office,
        report_at="2027-01-11T08:00:00+02:00",
        takeoff_at="2027-01-11T09:00:00+02:00",
        landing_at="2027-01-11T10:00:00+02:00",
        end_at="2027-01-11T12:00:00+02:00",
    )
    # Saturday night into the next week: shown in both weeks.
    over_the_end = create(
        office,
        report_at="2027-01-16T22:00:00+02:00",
        takeoff_at="2027-01-16T23:00:00+02:00",
        landing_at="2027-01-17T02:00:00+02:00",
        end_at="2027-01-17T04:00:00+02:00",
    )
    create(office, **{k: v.replace("01-12", "01-19") for k, v in NEW_SHIFT.items() if "_at" in k})
    aviv = person(session, "aviv")
    shift = session.get_one(ShiftDemand, later["id"])
    assignments.assign(session, boss, slot_of(shift), aviv)
    session.commit()

    listed = office.get(f"/weeks/{WEEK}/shifts").json()

    assert [s["id"] for s in listed] == [earlier["id"], later["id"], over_the_end["id"]]
    lead = listed[1]["positions"][0]
    assert lead["person"] == {"employee_id": aviv.id, "first_name": "aviv", "last_name": "Levi"}
    assert lead["missing"] is False
    assert [p["missing"] for p in listed[1]["positions"][1:]] == [True, True, True]
    next_week = office.get("/weeks/2027-01-17/shifts").json()
    assert [s["id"] for s in next_week][0] == over_the_end["id"]


def test_the_list_needs_a_sunday(office: TestClient) -> None:
    response = office.get("/weeks/2027-01-11/shifts")

    assert (response.status_code, response.json()) == (422, {"code": "not_a_week_start"})


# Cancelling


@pytest.fixture
def staffed(session: Session, office: TestClient, boss: Employee) -> dict[str, Any]:
    """A shift with Aviv as shift manager and Noa as technical lead."""
    created = create(office)
    shift = session.get_one(ShiftDemand, created["id"])
    assignments.assign(session, boss, slot_of(shift), person(session, "aviv"))
    assignments.assign(session, boss, slot_of(shift, JobRole.TECHNICIAN), person(session, "noa"))
    session.commit()
    return created


def cancel(office: TestClient, shift: dict[str, Any]) -> dict[str, Any]:
    response = office.post(
        f"/shifts/{shift['id']}/cancel", params={"version": shift["version"]}, json=CANCEL_BODY
    )
    assert response.status_code == 200, response.json()
    cancelled: dict[str, Any] = response.json()
    return cancelled


def test_cancelling_records_how_long_before_the_start_for_each_worker(
    session: Session,
    office: TestClient,
    staffed: dict[str, Any],
    set_now: Callable[[datetime], None],
) -> None:
    set_now(REPORT - timedelta(hours=18))

    cancelled = cancel(office, staffed)

    cancellation = cancelled["cancellation"]
    assert cancellation["notice_minutes"] == 18 * 60
    assert datetime.fromisoformat(cancellation["cancelled_at"]) == REPORT - timedelta(hours=18)
    assert [(w["first_name"], w["job_role"], w["position"]) for w in cancellation["workers"]] == [
        ("aviv", "operator", 1),
        ("noa", "technician", 1),
    ]
    # Nobody is on it any more, and nothing shows as missing.
    assert all(p["person"] is None and not p["missing"] for p in cancelled["positions"])
    assert office.get(f"/shifts/{staffed['id']}").json()["cancellation"] == cancellation
    entry = session.scalars(select(AuditEntry).where(AuditEntry.action == "shift_cancelled")).one()
    assert entry.after is not None
    assert entry.after["notice_minutes"] == 18 * 60


def test_cancelled_workers_are_free_for_another_shift(
    session: Session, office: TestClient, boss: Employee, staffed: dict[str, Any]
) -> None:
    cancel(office, staffed)
    aviv = session.scalars(select(Employee).where(Employee.first_name == "aviv")).one()
    same_time = make_shift(session, boss, TOOL_2C, REPORT)

    assignments.assign(session, boss, slot_of(same_time), aviv)  # no overlap any more


def test_nobody_can_be_put_on_a_cancelled_shift(
    session: Session, office: TestClient, boss: Employee, staffed: dict[str, Any]
) -> None:
    cancel(office, staffed)
    shift = session.get_one(ShiftDemand, staffed["id"])
    session.expire_all()

    with pytest.raises(assignments.CancelledShiftError):
        assignments.assign(session, boss, slot_of(shift, position=2), person(session, "dana"))
    assert assignments.missing_slots(session, shift) == []


def test_cancelling_after_the_start_gives_a_negative_notice(
    office: TestClient, staffed: dict[str, Any], set_now: Callable[[datetime], None]
) -> None:
    set_now(REPORT + timedelta(hours=2))

    assert cancel(office, staffed)["cancellation"]["notice_minutes"] == -120


def test_cancelling_twice_keeps_the_first_time(
    office: TestClient, staffed: dict[str, Any], set_now: Callable[[datetime], None]
) -> None:
    set_now(REPORT - timedelta(hours=18))
    first = cancel(office, staffed)
    set_now(REPORT - timedelta(hours=1))

    again = cancel(office, first)

    assert again["cancellation"] == first["cancellation"]


def test_an_old_copy_cannot_cancel(office: TestClient, staffed: dict[str, Any]) -> None:
    response = office.post(
        f"/shifts/{staffed['id']}/cancel", params={"version": 99}, json=CANCEL_BODY
    )

    assert (response.status_code, response.json()) == (409, {"code": "stale_data"})


@pytest.mark.parametrize("cancelled_index", [0, 1])
def test_a_shared_lead_keeps_leading_the_other_shift(
    session: Session, boss: Employee, set_now: Callable[[datetime], None], cancelled_index: int
) -> None:
    first = make_shift(session, boss, TOOL_2C, REPORT)
    second = make_shift(session, boss, TOOL_3B, REPORT)
    missions.link_shifts(session, boss, first, second)
    leader = person(session, "aviv")
    original = assignments.assign(session, boss, slot_of(first), leader)
    missions.share_lead(session, boss, original, slot_of(second))
    session.commit()
    pair = [first, second]

    shifts.cancel_shift(session, boss, pair[cancelled_index], shifts.CancelLabel.CANCELLED, "סיבה")
    session.commit()

    kept = pair[1 - cancelled_index]
    [left] = session.scalars(select(Assignment).where(Assignment.employee_id == leader.id))
    assert (left.shift_demand_id, left.position, left.shared_with_id) == (kept.id, 1, None)


@pytest.mark.parametrize(
    ("notice", "label"),
    [
        (timedelta(hours=-2), "within_12"),  # after the start
        (timedelta(hours=11, minutes=59), "within_12"),
        (timedelta(hours=12), "within_24"),  # "less than 12": exactly 12 is not
        (timedelta(hours=23, minutes=59), "within_24"),
        (timedelta(hours=24), "cancelled"),
        (timedelta(days=3), "cancelled"),
    ],
)
def test_a_cancellation_is_named_by_how_short_the_notice_was(
    office: TestClient,
    staffed: dict[str, Any],
    set_now: Callable[[datetime], None],
    notice: timedelta,
    label: str,
) -> None:
    set_now(REPORT - notice)

    assert cancel(office, staffed)["cancellation"]["label"] == label


def hide(office: TestClient, shift: dict[str, Any]) -> int:
    response = office.post(f"/shifts/{shift['id']}/hide", params={"version": shift["version"]})
    return response.status_code


def test_a_manager_takes_a_cancelled_shift_off_the_week_and_its_record_stays(
    session: Session, office: TestClient, staffed: dict[str, Any]
) -> None:
    cancelled = cancel(office, staffed)

    assert hide(office, cancelled) == 204

    assert office.get(f"/weeks/{WEEK}/shifts").json() == []
    kept = session.scalars(
        select(CancelledAssignment).where(CancelledAssignment.shift_demand_id == staffed["id"])
    ).all()
    assert len(kept) == 2  # still owed compensation
    assert office.get(f"/shifts/{staffed['id']}").json()["cancellation"] is not None
    entry = session.scalars(select(AuditEntry).where(AuditEntry.action == "shift_hidden")).one()
    assert entry.subject_id == staffed["id"]


def test_cancelling_takes_the_shift_off_the_week_at_once(
    session: Session, office: TestClient, staffed: dict[str, Any]
) -> None:
    cancel(office, staffed)

    assert office.get(f"/weeks/{WEEK}/shifts").json() == []
    kept = session.get_one(ShiftDemand, staffed["id"])
    assert kept.hidden_at is not None  # kept for the weekly recap


def test_only_a_cancelled_shift_can_be_taken_off_the_week(
    session: Session, office: TestClient, staffed: dict[str, Any]
) -> None:
    response = office.post(f"/shifts/{staffed['id']}/hide", params={"version": staffed["version"]})

    assert (response.status_code, response.json()) == (409, {"code": "shift_not_cancelled"})
    assert len(office.get(f"/weeks/{WEEK}/shifts").json()) == 1
    # The database refuses it too.
    with pytest.raises(IntegrityError, match="only_cancelled_hidden"):
        session.execute(
            text(
                "UPDATE shift_demand SET hidden_at = now(), "
                "hidden_by_id = (SELECT min(id) FROM employee) "
                f"WHERE id = {staffed['id']}"
            )
        )


def test_a_worker_cannot_take_a_shift_off_the_week(
    session: Session, office: TestClient, staffed: dict[str, Any]
) -> None:
    cancelled = cancel(office, staffed)
    new_user(session, "worker")

    with new_client() as client:
        log_in(client, "worker")
        response = client.post(
            f"/shifts/{staffed['id']}/hide", params={"version": cancelled["version"]}
        )

    assert response.status_code == 403


# The kind and the description of a cancellation (D34)


def test_cancelling_keeps_the_managers_kind_and_description(
    session: Session, office: TestClient, staffed: dict[str, Any]
) -> None:
    response = office.post(
        f"/shifts/{staffed['id']}/cancel",
        params={"version": staffed["version"]},
        json={"kind": "within_12", "note": "  תקלה בכלי  "},
    )

    assert response.status_code == 200
    shift = session.get_one(ShiftDemand, staffed["id"])
    assert (shift.cancel_kind, shift.cancel_note) == ("within_12", "תקלה בכלי")
    entry = session.scalars(select(AuditEntry).where(AuditEntry.action == "shift_cancelled")).one()
    assert entry.after is not None and entry.after["kind"] == "within_12"
    # The description is free text and stays out of the audit log.
    assert "תקלה" not in str(entry.after)


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ({"kind": "cancelled", "note": ""}, "invalid_input"),
        ({"kind": "cancelled", "note": "   "}, "invalid_cancel_note"),
        ({"kind": "cancelled", "note": "א" * 101}, "invalid_input"),
        ({"kind": "later", "note": "סיבה"}, "invalid_input"),
        ({"kind": "cancelled"}, "invalid_input"),
        ({"note": "סיבה"}, "invalid_input"),
    ],
)
def test_a_cancellation_needs_a_known_kind_and_a_short_description(
    session: Session, office: TestClient, staffed: dict[str, Any], body: dict[str, Any], code: str
) -> None:
    response = office.post(
        f"/shifts/{staffed['id']}/cancel", params={"version": staffed["version"]}, json=body
    )

    assert (response.status_code, response.json()["code"]) == (422, code)
    assert session.get_one(ShiftDemand, staffed["id"]).cancelled_at is None


def test_a_description_of_exactly_100_letters_is_kept(
    session: Session, office: TestClient, staffed: dict[str, Any]
) -> None:
    body = {"kind": "cancelled", "note": "א" * 100}
    response = office.post(
        f"/shifts/{staffed['id']}/cancel", params={"version": staffed["version"]}, json=body
    )

    assert response.status_code == 200
    assert session.get_one(ShiftDemand, staffed["id"]).cancel_note == "א" * 100


def test_cancelling_twice_keeps_the_first_kind_and_description(
    session: Session, office: TestClient, boss: Employee, staffed: dict[str, Any]
) -> None:
    cancel(office, staffed)
    shift = session.get_one(ShiftDemand, staffed["id"])

    shifts.cancel_shift(session, boss, shift, shifts.CancelLabel.WITHIN_12, "אחר")
    session.commit()

    session.refresh(shift)
    assert (shift.cancel_kind, shift.cancel_note) == ("cancelled", "סיבה")


@pytest.mark.parametrize(
    ("hours_before", "suggested"),
    [
        (11.9, "within_12"),
        (12, "within_24"),
        (23.9, "within_24"),
        (24, "cancelled"),
        (-1, "within_12"),
    ],
)
def test_the_dialog_suggests_the_kind_the_notice_gives(
    office: TestClient,
    staffed: dict[str, Any],
    set_now: Callable[[datetime], None],
    hours_before: float,
    suggested: str,
) -> None:
    set_now(REPORT - timedelta(hours=hours_before))

    shown = office.get(f"/shifts/{staffed['id']}").json()

    assert shown["suggested_cancel_kind"] == suggested


def test_a_cancelled_shift_suggests_nothing(office: TestClient, staffed: dict[str, Any]) -> None:
    cancel(office, staffed)

    assert office.get(f"/shifts/{staffed['id']}").json()["suggested_cancel_kind"] is None


def test_the_database_refuses_a_kind_without_a_cancellation_or_a_long_description(
    session: Session, staffed: dict[str, Any]
) -> None:
    for change in [
        "cancel_kind = 'cancelled', cancel_note = 'x'",
        "cancelled_at = now(), cancelled_by_id = (SELECT min(id) FROM employee), "
        f"cancel_kind = 'cancelled', cancel_note = '{'x' * 101}'",
        "cancelled_at = now(), cancelled_by_id = (SELECT min(id) FROM employee), "
        "cancel_kind = 'cancelled'",
    ]:
        with pytest.raises(IntegrityError):
            session.execute(text(f"UPDATE shift_demand SET {change} WHERE id = {staffed['id']}"))
        session.rollback()


def test_a_worker_cannot_cancel(session: Session, staffed: dict[str, Any]) -> None:
    new_user(session, "worker")
    with new_client() as client:
        log_in(client, "worker")
        response = client.post(
            f"/shifts/{staffed['id']}/cancel",
            params={"version": staffed["version"]},
            json={"kind": "cancelled", "note": "סיבה"},
        )

    assert response.status_code == 403
    assert session.get_one(ShiftDemand, staffed["id"]).cancelled_at is None


def publish(session: Session, boss: Employee) -> None:
    """Publish the week, first approving whoever is below their contract."""
    for entry in shortfalls.week_shortfalls(session, boss, WEEK):
        shortfalls.approve(
            session,
            boss,
            WEEK,
            entry.employee.id,
            contract=entry.contract,
            assignment_ids=entry.assignment_ids,
        )
    publication.publish_week(session, boss, WEEK)
    session.commit()


def test_a_shift_taken_off_the_week_leaves_the_published_roster(
    session: Session, office: TestClient, boss: Employee, staffed: dict[str, Any]
) -> None:
    publish(session, boss)
    cancel(office, staffed)
    # Gone for workers at once, before the next publish.
    assert office.get(f"/weeks/{WEEK}/public-shifts").json() == []

    publish(session, boss)

    assert office.get(f"/weeks/{WEEK}/public-shifts").json() == []
    latest = session.scalars(
        select(RosterPublicationVersion).order_by(RosterPublicationVersion.number.desc())
    ).first()
    assert latest is not None
    assert latest.roster == []


# Deleting


def test_a_shift_nobody_was_on_can_be_deleted(office: TestClient) -> None:
    created = create(office)

    response = office.delete(f"/shifts/{created['id']}", params={"version": created["version"]})

    assert response.status_code == 204
    assert office.get(f"/shifts/{created['id']}").json() == {"code": "not_found"}


def test_a_shift_with_people_must_be_cancelled_instead(
    office: TestClient, staffed: dict[str, Any]
) -> None:
    refused = office.delete(f"/shifts/{staffed['id']}", params={"version": staffed["version"]})
    cancelled = cancel(office, staffed)
    still_refused = office.delete(
        f"/shifts/{staffed['id']}", params={"version": cancelled["version"]}
    )

    assert refused.json() == still_refused.json() == {"code": "shift_has_people"}
    assert refused.status_code == still_refused.status_code == 409


def test_the_database_keeps_a_cancelled_shifts_record(
    session: Session, office: TestClient, staffed: dict[str, Any]
) -> None:
    cancel(office, staffed)

    with pytest.raises(IntegrityError, match="cancelled_assignment"):
        session.execute(text(f"DELETE FROM shift_demand WHERE id = {staffed['id']}"))


def test_deleting_one_shift_of_a_mission_ends_the_mission(session: Session, boss: Employee) -> None:
    first = make_shift(session, boss, TOOL_2C, REPORT)
    second = make_shift(session, boss, TOOL_3B, REPORT)
    missions.link_shifts(session, boss, first, second)
    session.commit()

    shifts.delete_shift(session, boss, first)
    session.commit()

    session.expire_all()
    assert session.get_one(ShiftDemand, second.id).joint_mission_id is None
    assert session.scalars(select(JointMission)).all() == []


def test_the_database_requires_who_and_when_for_a_cancellation(
    session: Session, office: TestClient
) -> None:
    created = create(office)

    with pytest.raises(IntegrityError, match="cancellation_records_who_and_when"):
        session.execute(
            text(f"UPDATE shift_demand SET cancelled_at = now() WHERE id = {created['id']}")
        )
