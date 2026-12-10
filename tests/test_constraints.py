from datetime import date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.db import get_engine
from app.local_time import LOCAL_ZONE
from app.models import DayPreference, Employee, EmployeeConstraint, PermissionRole
from app.services.people.permissions import NotOwnerError
from app.services.planning import constraints
from tests.factories import make_employee

START = datetime(2027, 1, 3, 12, 0, tzinfo=LOCAL_ZONE)
DAY = date(2027, 1, 5)

# The entries below are in a week that employees can still edit.
pytestmark = pytest.mark.usefixtures("set_now")


def _saved_employee(session: Session, email: str, **overrides: Any) -> Employee:
    employee = make_employee(work_email=email, **overrides)
    session.add(employee)
    session.commit()
    return employee


@pytest.fixture
def owner(session: Session) -> Employee:
    return _saved_employee(session, "owner@example.com")


@pytest.fixture
def colleague(session: Session) -> Employee:
    # A shift manager has no permission over other people's entries.
    return _saved_employee(session, "colleague@example.com", is_shift_manager=True)


@pytest.fixture
def manager(session: Session) -> Employee:
    return _saved_employee(session, "manager@example.com", permission_role=PermissionRole.MANAGER)


def add(session: Session, actor: Employee, owner: Employee, **overrides: Any) -> EmployeeConstraint:
    fields: dict[str, Any] = {
        "start_at": START,
        "end_at": START + timedelta(days=2, hours=2),
        "reason": "wedding",
    }
    return constraints.add_constraint(session, actor, employee_id=owner.id, **(fields | overrides))


@pytest.fixture
def constraint(session: Session, owner: Employee) -> EmployeeConstraint:
    constraint = add(session, owner, owner)
    session.commit()
    return constraint


@pytest.fixture
def preference(session: Session, owner: Employee) -> DayPreference:
    preference = constraints.add_preference(session, owner, employee_id=owner.id, day=DAY)
    session.commit()
    return preference


def change(
    session: Session, actor: Employee, constraint: EmployeeConstraint, reason: str = "exam"
) -> EmployeeConstraint:
    return constraints.update_constraint(
        session,
        actor,
        constraint,
        start_at=constraint.start_at,
        end_at=constraint.end_at,
        reason=reason,
        details=None,
    )


def test_owner_manages_their_own_constraint(
    session: Session, owner: Employee, constraint: EmployeeConstraint
) -> None:
    change(session, owner, constraint)
    assert (constraint.reason, constraint.last_edited_by_id) == ("exam", owner.id)

    constraints.delete_entry(session, owner, constraint)
    assert session.query(EmployeeConstraint).count() == 0


def test_manager_can_change_anyones_constraint(
    session: Session, owner: Employee, manager: Employee
) -> None:
    constraint = add(session, manager, owner)
    assert constraint.last_edited_by_id == manager.id

    change(session, manager, constraint)
    constraints.delete_entry(session, manager, constraint)


def test_editor_is_recorded_on_every_change(
    session: Session, owner: Employee, manager: Employee, constraint: EmployeeConstraint
) -> None:
    change(session, manager, constraint)
    assert constraint.last_edited_by_id == manager.id

    owners_version = change(session, owner, constraint)
    assert owners_version.last_edited_by_id == owner.id
    assert constraint.last_edited_by_id == manager.id


def test_colleague_cannot_add_change_or_delete_a_constraint(
    session: Session, owner: Employee, colleague: Employee, constraint: EmployeeConstraint
) -> None:
    with pytest.raises(NotOwnerError):
        add(session, colleague, owner)
    with pytest.raises(NotOwnerError):
        change(session, colleague, constraint)
    with pytest.raises(NotOwnerError):
        constraints.delete_entry(session, colleague, constraint)

    assert session.query(EmployeeConstraint).one().reason == "wedding"


def test_colleague_cannot_add_change_or_delete_a_preference(
    session: Session, owner: Employee, colleague: Employee, preference: DayPreference
) -> None:
    with pytest.raises(NotOwnerError):
        constraints.add_preference(session, colleague, employee_id=owner.id, day=DAY)
    with pytest.raises(NotOwnerError):
        constraints.update_preference(session, colleague, preference, day=DAY, note="x")
    with pytest.raises(NotOwnerError):
        constraints.delete_entry(session, colleague, preference)

    assert session.query(DayPreference).one().note is None


def test_owner_and_manager_change_a_preference(
    session: Session, owner: Employee, manager: Employee, preference: DayPreference
) -> None:
    constraints.update_preference(session, owner, preference, day=DAY, note="morning")
    assert preference.note == "morning"

    constraints.update_preference(session, manager, preference, day=DAY, note=None)
    assert preference.last_edited_by_id == manager.id

    # It is now a manager's entry, so the owner's deletion only hides it.
    constraints.delete_entry(session, owner, preference)
    assert constraints.counted_entries([preference], submitted=True) == []
    assert constraints.counted_entries([preference], submitted=False) == [preference]


def test_owner_deletes_their_own_preference(
    session: Session, owner: Employee, preference: DayPreference
) -> None:
    constraints.delete_entry(session, owner, preference)

    assert session.query(DayPreference).count() == 0


@pytest.mark.parametrize("field", ["start_at", "end_at"])
def test_times_need_a_time_zone(session: Session, owner: Employee, field: str) -> None:
    naive = datetime(2027, 1, 4, 12, 0)

    with pytest.raises(constraints.InvalidConstraintError):
        add(session, owner, owner, **{field: naive})


@pytest.mark.parametrize(
    ("statement", "rule"),
    [
        ("employee_constraint SET end_at = start_at", "ends_after_start"),
        ("employee_constraint SET reason = ' '", "reason_not_blank"),
        ("employee_constraint SET employee_id = 999", "fk_employee_constraint_employee_id"),
        ("day_preference SET employee_id = 999", "fk_day_preference_employee_id"),
        ("employee_constraint SET replaced_by_owner = true", "only_manager_entries_replaced"),
        ("day_preference SET replaced_by_owner = true", "only_manager_entries_replaced"),
    ],
)
def test_database_rejects_bad_data(
    session: Session,
    constraint: EmployeeConstraint,
    preference: DayPreference,
    statement: str,
    rule: str,
) -> None:
    # Raw SQL skips the Python checks, so this tests the database constraint itself.
    with pytest.raises(IntegrityError, match=rule):
        session.execute(text(f"UPDATE {statement}"))


def test_one_preference_per_employee_per_day(
    session: Session, owner: Employee, preference: DayPreference
) -> None:
    with pytest.raises(IntegrityError, match="uq_day_preference_employee_id_day"):
        constraints.add_preference(session, owner, employee_id=owner.id, day=DAY)


def counted(session: Session, *, submitted: bool) -> list[str]:
    """The reasons of the constraints that count."""
    rows = session.query(EmployeeConstraint).order_by(EmployeeConstraint.id)
    return [c.reason for c in constraints.counted_entries(rows, submitted=submitted)]


@pytest.fixture
def managers_constraint(session: Session, owner: Employee, manager: Employee) -> EmployeeConstraint:
    constraint = add(session, manager, owner, reason="course")
    session.commit()
    return constraint


def test_unsubmitted_entries_of_the_owner_are_ignored(
    session: Session, constraint: EmployeeConstraint, managers_constraint: EmployeeConstraint
) -> None:
    assert counted(session, submitted=False) == ["course"]
    assert counted(session, submitted=True) == ["wedding", "course"]


def test_owners_change_to_a_managers_entry_counts_only_if_submitted(
    session: Session, owner: Employee, managers_constraint: EmployeeConstraint
) -> None:
    owners_version = change(session, owner, managers_constraint, reason="exam")
    # Editing it again changes the owner's row and still leaves the manager's alone.
    change(session, owner, owners_version, reason="trip")
    session.commit()

    assert counted(session, submitted=False) == ["course"]
    assert counted(session, submitted=True) == ["trip"]


def test_owners_deletion_of_a_managers_entry_counts_only_if_submitted(
    session: Session, owner: Employee, managers_constraint: EmployeeConstraint
) -> None:
    constraints.delete_entry(session, owner, managers_constraint)
    session.commit()

    assert counted(session, submitted=False) == ["course"]
    assert counted(session, submitted=True) == []


def test_managers_entry_stands_after_owner_deletes_their_replacement(
    session: Session, owner: Employee, managers_constraint: EmployeeConstraint
) -> None:
    owners_version = change(session, owner, managers_constraint)

    constraints.delete_entry(session, owner, owners_version)

    assert counted(session, submitted=False) == ["course"]
    assert counted(session, submitted=True) == []


def test_owner_cannot_touch_a_replaced_entry_again(
    session: Session, owner: Employee, managers_constraint: EmployeeConstraint
) -> None:
    change(session, owner, managers_constraint)

    with pytest.raises(constraints.ReplacedEntryError):
        change(session, owner, managers_constraint)
    with pytest.raises(constraints.ReplacedEntryError):
        constraints.delete_entry(session, owner, managers_constraint)


def test_managers_edit_makes_an_owners_entry_count(
    session: Session, manager: Employee, constraint: EmployeeConstraint
) -> None:
    change(session, manager, constraint, reason="agreed")

    assert counted(session, submitted=False) == ["agreed"]


@pytest.mark.parametrize("edit_managers_row", [True, False])
def test_managers_edit_leaves_a_single_version(
    session: Session,
    owner: Employee,
    manager: Employee,
    managers_constraint: EmployeeConstraint,
    edit_managers_row: bool,
) -> None:
    owners_version = change(session, owner, managers_constraint)
    target = managers_constraint if edit_managers_row else owners_version

    change(session, manager, target, reason="final")
    session.commit()

    assert counted(session, submitted=False) == ["final"]
    assert counted(session, submitted=True) == ["final"]
    assert session.query(EmployeeConstraint).count() == 1


@pytest.mark.parametrize("delete_managers_row", [True, False])
def test_managers_deletion_removes_both_versions(
    session: Session,
    owner: Employee,
    manager: Employee,
    managers_constraint: EmployeeConstraint,
    delete_managers_row: bool,
) -> None:
    owners_version = change(session, owner, managers_constraint)
    target = managers_constraint if delete_managers_row else owners_version

    constraints.delete_entry(session, manager, target)
    session.commit()

    assert session.query(EmployeeConstraint).count() == 0


def test_owner_changes_the_note_of_a_managers_preference(
    session: Session, owner: Employee, manager: Employee
) -> None:
    original = constraints.add_preference(
        session, manager, employee_id=owner.id, day=DAY, note="manager"
    )

    # Both rows are for the same day, which the unique rule must allow.
    owners_version = constraints.update_preference(session, owner, original, day=DAY, note="owner")
    session.commit()

    rows = [original, owners_version]
    assert constraints.counted_entries(rows, submitted=False) == [original]
    assert constraints.counted_entries(rows, submitted=True) == [owners_version]
    assert original.note == "manager"


def test_two_employees_may_prefer_the_same_day(
    session: Session, colleague: Employee, preference: DayPreference
) -> None:
    constraints.add_preference(session, colleague, employee_id=colleague.id, day=DAY)
    session.commit()


def test_stale_constraint_update_is_rejected(
    session: Session, constraint: EmployeeConstraint
) -> None:
    with Session(get_engine()) as first, Session(get_engine()) as second:
        first_copy = first.get_one(EmployeeConstraint, constraint.id)
        second_copy = second.get_one(EmployeeConstraint, constraint.id)

        first_copy.reason = "first"
        first.commit()

        second_copy.reason = "second"
        with pytest.raises(StaleDataError):
            second.commit()


def test_stale_preference_update_is_rejected(session: Session, preference: DayPreference) -> None:
    with Session(get_engine()) as first, Session(get_engine()) as second:
        first_copy = first.get_one(DayPreference, preference.id)
        second_copy = second.get_one(DayPreference, preference.id)

        first_copy.note = "first"
        first.commit()

        second_copy.note = "second"
        with pytest.raises(StaleDataError):
            second.commit()
