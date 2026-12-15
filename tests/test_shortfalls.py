"""People below their contract: the list, the reason, the manager's ticks, and publishing
being refused until everyone is ticked (`app/services/planning/shortfalls.py`).
"""

from collections.abc import Callable, Iterator
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    AuditEntry,
    ContractShortfallApproval,
    Employee,
    PermissionRole,
    RosterPublication,
    ShiftDemand,
)
from app.services import cleanup
from app.services.people.permissions import NotAManagerError
from app.services.planning import constraints, publication, shortfalls, submissions
from app.services.planning.shortfalls import Reason
from app.services.rostering import assignments, shifts
from tests.approvals import approve_all
from tests.test_scheduling import MONDAY, WEEK, add_person, add_shift, lead
from tests.test_users_api import log_in, new_client, new_user

TUESDAY = MONDAY + timedelta(days=1)
URL = f"/weeks/{WEEK}/shortfalls"


@pytest.fixture(autouse=True)
def clock(set_now: Callable[[datetime], None]) -> None:
    pass  # the default "now"


@pytest.fixture
def boss(session: Session) -> Employee:
    return add_person(
        session, "boss", permission_role="manager", is_operator=False, operator_2c=False
    )


def found(session: Session, boss: Employee) -> dict[str, shortfalls.Shortfall]:
    return {s.employee.first_name: s for s in shortfalls.week_shortfalls(session, boss, WEEK)}


def put(session: Session, boss: Employee, shift: ShiftDemand, person: Employee) -> None:
    """On the shift's operator lead position."""
    slot = next(s for s in shift.slots if s.job_role == "operator" and s.position == 1)
    assignments.assign(session, boss, slot, person, confirm_unavailable=True)


def tick(session: Session, boss: Employee, entry: shortfalls.Shortfall) -> None:
    shortfalls.approve(
        session,
        boss,
        WEEK,
        entry.employee.id,
        contract=entry.contract,
        assignment_ids=entry.assignment_ids,
    )


def test_only_those_below_their_contract_are_listed(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana", shifts_per_week=1)
    lead(session, "noa", shifts_per_week=2)
    put(session, boss, add_shift(session, boss), dana)

    listed = found(session, boss)

    assert list(listed) == ["noa"]
    assert (listed["noa"].held, listed["noa"].contract) == (0, 2)


def test_deactivated_people_are_not_listed(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana")
    dana.deactivated_at = MONDAY - timedelta(days=30)
    dana.deactivated_by_id = boss.id
    session.flush()

    assert found(session, boss) == {}


def test_asked_for_fewer(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana", shifts_per_week=3)
    submissions.set_desired_shifts(session, dana, dana.id, WEEK, 1)
    submissions.submit_week(session, dana, dana.id, WEEK)
    add_shift(session, boss)

    entry = found(session, boss)["dana"]

    assert (entry.reason, entry.asked) == (Reason.ASKED_FOR_FEWER, 1)


def test_the_managers_lower_number_counts_as_asking_for_fewer(
    session: Session, boss: Employee
) -> None:
    dana = lead(session, "dana", shifts_per_week=3)
    submissions.set_desired_shifts(session, boss, dana.id, WEEK, 2)

    assert found(session, boss)["dana"].reason == Reason.ASKED_FOR_FEWER


def test_not_available(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana", shifts_per_week=1)
    add_shift(session, boss)
    constraints.add_constraint(
        session, boss, employee_id=dana.id, start_at=MONDAY, end_at=TUESDAY, reason="x"
    )

    assert found(session, boss)["dana"].reason == Reason.NOT_AVAILABLE


def test_constraints_that_were_never_sent_are_not_the_reason(
    session: Session, boss: Employee
) -> None:
    dana = lead(session, "dana", shifts_per_week=1)
    add_shift(session, boss)
    constraints.add_constraint(
        session, dana, employee_id=dana.id, start_at=MONDAY, end_at=TUESDAY, reason="x"
    )

    assert found(session, boss)["dana"].reason == Reason.POSITION_FREE


def test_shifts_too_close_to_work_both_do_not_count_twice(session: Session, boss: Employee) -> None:
    # Two shifts at the same time on Monday, and one on Tuesday that dana cannot do: of
    # the two shifts dana could have worked, the constraint leaves one.
    dana = lead(session, "dana", shifts_per_week=2)
    add_shift(session, boss)
    add_shift(session, boss)
    add_shift(session, boss, TUESDAY)
    constraints.add_constraint(
        session,
        boss,
        employee_id=dana.id,
        start_at=TUESDAY,
        end_at=TUESDAY + timedelta(hours=8),
        reason="x",
    )

    assert found(session, boss)["dana"].reason == Reason.NOT_AVAILABLE


def test_a_week_with_too_few_shifts_is_not_blamed_on_constraints(
    session: Session, boss: Employee
) -> None:
    dana = lead(session, "dana", shifts_per_week=4)
    put(session, boss, add_shift(session, boss), dana)
    # A constraint on a day without shifts costs nothing.
    constraints.add_constraint(
        session,
        boss,
        employee_id=dana.id,
        start_at=MONDAY + timedelta(days=3),
        end_at=MONDAY + timedelta(days=4),
        reason="x",
    )

    assert found(session, boss)["dana"].reason == Reason.NO_POSITION_LEFT


def test_a_position_is_still_free(session: Session, boss: Employee) -> None:
    lead(session, "dana", shifts_per_week=1)
    add_shift(session, boss)

    assert found(session, boss)["dana"].reason == Reason.POSITION_FREE


def test_no_position_left_when_someone_else_has_it(session: Session, boss: Employee) -> None:
    lead(session, "dana", shifts_per_week=1)
    noa = lead(session, "noa", shifts_per_week=1)
    put(session, boss, add_shift(session, boss), noa)

    assert found(session, boss)["dana"].reason == Reason.NO_POSITION_LEFT


def test_a_night_shift_belongs_to_the_week_it_reports_in(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana", shifts_per_week=1)
    saturday_night = MONDAY + timedelta(days=5, hours=14)  # 22:00 to 06:00 on Sunday
    put(session, boss, add_shift(session, boss, saturday_night), dana)

    assert found(session, boss) == {}


def test_publishing_is_refused_until_everyone_is_ticked(session: Session, boss: Employee) -> None:
    lead(session, "dana")
    lead(session, "noa")
    add_shift(session, boss)

    with pytest.raises(shortfalls.ShortfallsNotApprovedError) as refused:
        publication.publish_week(session, boss, WEEK)
    assert refused.value.waiting == 2
    tick(session, boss, found(session, boss)["dana"])
    with pytest.raises(shortfalls.ShortfallsNotApprovedError):
        publication.publish_week(session, boss, WEEK)
    assert session.scalar(select(RosterPublication)) is None

    tick(session, boss, found(session, boss)["noa"])
    publication.publish_week(session, boss, WEEK)

    assert session.scalar(select(RosterPublication)) is not None


def test_a_tick_records_who_and_when_in_the_action_log(session: Session, boss: Employee) -> None:
    lead(session, "dana", shifts_per_week=2)
    tick(session, boss, found(session, boss)["dana"])

    approval = found(session, boss)["dana"].approval
    assert approval is not None
    assert approval.by.id == boss.id
    assert approval.row.approved_at is not None
    entry = session.scalars(
        select(AuditEntry).where(AuditEntry.action == "shortfall_approved")
    ).one()
    assert entry.actor_id == boss.id
    assert entry.after is not None
    assert (entry.after["held"], entry.after["contract"]) == (0, 2)


def test_ticking_twice_keeps_one_row(session: Session, boss: Employee) -> None:
    lead(session, "dana")
    tick(session, boss, found(session, boss)["dana"])
    tick(session, boss, found(session, boss)["dana"])

    assert len(session.scalars(select(ContractShortfallApproval)).all()) == 1


def test_a_tick_is_removed_and_logged(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana")
    tick(session, boss, found(session, boss)["dana"])

    shortfalls.remove_approval(session, boss, WEEK, dana.id)
    shortfalls.remove_approval(session, boss, WEEK, dana.id)  # nothing left to remove

    assert found(session, boss)["dana"].approval is None
    removed = session.scalars(
        select(AuditEntry).where(AuditEntry.action == "shortfall_approval_removed")
    ).all()
    assert len(removed) == 1


def test_a_tick_is_cleared_when_the_person_gets_a_shift(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana", shifts_per_week=3)
    tick(session, boss, found(session, boss)["dana"])

    put(session, boss, add_shift(session, boss), dana)

    assert found(session, boss)["dana"].approval is None


def test_a_tick_is_cleared_when_one_shift_is_swapped_for_another(
    session: Session, boss: Employee
) -> None:
    dana = lead(session, "dana", shifts_per_week=3)
    first = add_shift(session, boss)
    second = add_shift(session, boss, TUESDAY)
    put(session, boss, first, dana)
    tick(session, boss, found(session, boss)["dana"])

    [held] = assignments.upcoming_assignments(session, dana.id)
    assignments.unassign(session, boss, held)
    put(session, boss, second, dana)

    entry = found(session, boss)["dana"]
    assert (entry.held, entry.approval) == (1, None)


def test_a_tick_is_cleared_when_a_shift_is_cancelled(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana", shifts_per_week=3)
    shift = add_shift(session, boss)
    put(session, boss, shift, dana)
    tick(session, boss, found(session, boss)["dana"])

    shifts.cancel_shift(session, boss, shift, shifts.CancelLabel.CANCELLED, "סיבה")

    assert found(session, boss)["dana"].approval is None


def test_a_tick_is_cleared_when_the_contract_changes(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana", shifts_per_week=2)
    tick(session, boss, found(session, boss)["dana"])

    dana.shifts_per_week = 3
    session.flush()

    assert found(session, boss)["dana"].approval is None


def test_another_persons_change_keeps_the_tick(session: Session, boss: Employee) -> None:
    lead(session, "dana")
    noa = lead(session, "noa")
    tick(session, boss, found(session, boss)["dana"])

    put(session, boss, add_shift(session, boss), noa)

    assert found(session, boss)["dana"].approval is not None


def test_a_tick_on_what_has_since_changed_is_refused(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana", shifts_per_week=3)
    shown = found(session, boss)["dana"]
    put(session, boss, add_shift(session, boss), dana)

    with pytest.raises(shortfalls.ShortfallChangedError):
        tick(session, boss, shown)


def test_someone_not_on_the_list_cannot_be_ticked(session: Session, boss: Employee) -> None:
    with pytest.raises(shortfalls.ShortfallChangedError):
        shortfalls.approve(session, boss, WEEK, boss.id, contract=1, assignment_ids=[])


def test_only_a_manager(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana")

    with pytest.raises(NotAManagerError):
        shortfalls.week_shortfalls(session, dana, WEEK)
    with pytest.raises(NotAManagerError):
        shortfalls.approve(session, dana, WEEK, dana.id, contract=5, assignment_ids=[])
    with pytest.raises(NotAManagerError):
        shortfalls.remove_approval(session, dana, WEEK, dana.id)


@pytest.mark.parametrize("field, value", [("week_start", MONDAY.date()), ("contract", 0)])
def test_the_database_refuses_a_bad_row(
    session: Session, boss: Employee, field: str, value: object
) -> None:
    values: dict[str, object] = {
        "week_start": WEEK,
        "employee_id": boss.id,
        "contract": 1,
        "assignment_ids": [],
        "approved_by_id": boss.id,
        "approved_at": MONDAY,
    }
    session.add(ContractShortfallApproval(**(values | {field: value})))

    with pytest.raises(IntegrityError):
        session.flush()


def test_old_ticks_are_cleaned_up(
    session: Session, boss: Employee, set_now: Callable[[datetime], None]
) -> None:
    lead(session, "dana")
    approve_all(session, boss, WEEK)

    set_now(MONDAY + timedelta(days=3 * 365))
    removed = cleanup.remove_old_data(session)

    assert removed["contract approvals"] == 1


# --- the requests ---


@pytest.fixture
def clients(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[TestClient, TestClient]]:
    """A logged-in manager and a logged-in worker with a contract."""
    monkeypatch.setenv("COOKIE_SECURE", "true")
    new_user(session, "boss", permission_role=PermissionRole.MANAGER, is_operator=False)
    new_user(session, "dana", operator_2c=True, shifts_per_week=2)
    with new_client() as office, new_client() as worker:
        assert log_in(office, "boss").status_code == 200
        assert log_in(worker, "dana").status_code == 200
        yield office, worker


def test_list_tick_publish_untick(clients: tuple[TestClient, TestClient]) -> None:
    office, _ = clients
    refused = office.post(f"/weeks/{WEEK}/publish")
    assert refused.status_code == 409
    assert refused.json() == {"code": "shortfalls_not_approved", "details": {"waiting": 1}}

    [entry] = office.get(URL).json()["people"]
    assert (entry["held"], entry["contract"], entry["approval"]) == (0, 2, None)
    approval = f"{URL}/{entry['person']['employee_id']}/approval"
    seen = {"contract": entry["contract"], "assignment_ids": entry["assignment_ids"]}
    assert office.put(approval, json=seen).status_code == 204

    [ticked] = office.get(URL).json()["people"]
    assert ticked["approval"]["approved_by"]["first_name"]
    assert office.post(f"/weeks/{WEEK}/publish").status_code == 200

    assert office.delete(approval).status_code == 204
    assert office.post(f"/weeks/{WEEK}/publish").status_code == 409


def test_a_stale_tick_is_a_conflict(clients: tuple[TestClient, TestClient]) -> None:
    office, _ = clients
    [entry] = office.get(URL).json()["people"]
    approval = f"{URL}/{entry['person']['employee_id']}/approval"

    response = office.put(approval, json={"contract": 5, "assignment_ids": []})

    assert (response.status_code, response.json()["code"]) == (409, "stale_data")


def test_an_employee_can_neither_see_nor_tick(clients: tuple[TestClient, TestClient]) -> None:
    office, worker = clients
    [entry] = office.get(URL).json()["people"]
    approval = f"{URL}/{entry['person']['employee_id']}/approval"
    seen = {"contract": 2, "assignment_ids": []}

    assert worker.get(URL).status_code == 403
    assert worker.put(approval, json=seen).status_code == 403
    assert worker.delete(approval).status_code == 403


def test_a_week_starts_on_sunday(clients: tuple[TestClient, TestClient]) -> None:
    office, _ = clients

    assert office.get(f"/weeks/{MONDAY.date()}/shortfalls").status_code == 422
