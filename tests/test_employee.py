import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.db import get_engine
from app.models import Employee, PermissionRole
from tests.factories import make_employee


def assert_rejected(session: Session, employee: Employee, constraint: str) -> None:
    session.add(employee)
    # Matching the constraint name proves the row failed for the reason under test.
    with pytest.raises(IntegrityError, match=constraint):
        session.commit()


def test_saves_an_employee_with_both_job_roles(session: Session) -> None:
    employee = make_employee(
        is_operator=True,
        is_technician=True,
        operator_2c=True,
        operator_3b=True,
        technician_2c=True,
        technician_3b=True,
        is_shift_manager=True,
        is_technical_lead=True,
    )
    session.add(employee)
    session.commit()

    assert employee.id is not None
    assert employee.version == 1


def test_one_person_can_be_both_a_general_manager_and_a_shift_manager(session: Session) -> None:
    session.add(make_employee(permission_role=PermissionRole.MANAGER, is_shift_manager=True))

    session.commit()


def test_manager_may_have_no_job_role(session: Session) -> None:
    session.add(make_employee(permission_role=PermissionRole.MANAGER, is_operator=False))

    session.commit()


def test_employee_must_have_a_job_role(session: Session) -> None:
    assert_rejected(session, make_employee(is_operator=False), "employee_has_job_role")


@pytest.mark.parametrize(
    ("flag", "missing_role"),
    [("is_shift_manager", "is_operator"), ("is_technical_lead", "is_technician")],
)
def test_a_lead_flag_requires_the_matching_job_role(
    session: Session, flag: str, missing_role: str
) -> None:
    # Give the employee only the other job role, then set the flag.
    other_role = "is_technician" if missing_role == "is_operator" else "is_operator"
    employee = make_employee(**{missing_role: False, other_role: True, flag: True})

    assert_rejected(session, employee, f"{flag}_needs_{missing_role}")


@pytest.mark.parametrize(
    ("flag", "missing_role"),
    [
        ("operator_2c", "is_operator"),
        ("operator_3b", "is_operator"),
        ("technician_2c", "is_technician"),
        ("technician_3b", "is_technician"),
    ],
)
def test_certification_requires_the_matching_job_role(
    session: Session, flag: str, missing_role: str
) -> None:
    other_role = "is_technician" if missing_role == "is_operator" else "is_operator"
    employee = make_employee(**{missing_role: False, other_role: True, flag: True})

    assert_rejected(session, employee, "certification_needs_role")


def test_a_job_role_cannot_be_taken_away_while_certified(session: Session) -> None:
    session.add(make_employee(is_technician=True, operator_2c=True))
    session.commit()

    # Raw SQL: the app removes both in one change.
    session.execute(text("UPDATE employee SET is_operator = false"))
    with pytest.raises(IntegrityError, match="certification_needs_role"):
        session.commit()


def test_a_job_role_and_its_certifications_go_together(session: Session) -> None:
    employee = make_employee(is_technician=True, operator_2c=True)
    session.add(employee)
    session.commit()

    employee.is_operator = False
    employee.certifications = []
    session.commit()

    assert (employee.is_operator, employee.flies) == (False, frozenset())


@pytest.mark.parametrize("field", ["first_name", "last_name", "work_email"])
def test_text_fields_cannot_be_blank(session: Session, field: str) -> None:
    assert_rejected(session, make_employee(**{field: "   "}), f"{field}_not_blank")


@pytest.mark.parametrize(
    "field", ["first_name", "last_name", "work_email", "permission_role", "driver_license"]
)
def test_required_fields_cannot_be_empty(session: Session, field: str) -> None:
    assert_rejected(session, make_employee(**{field: None}), field)


def test_shifts_per_week_cannot_be_negative(session: Session) -> None:
    assert_rejected(session, make_employee(shifts_per_week=-1), "shifts_per_week_not_negative")


@pytest.mark.parametrize("field", ["permission_role", "driver_license"])
def test_database_rejects_unknown_choices(session: Session, field: str) -> None:
    # Raw SQL skips the Python checks, so this tests the database constraint itself.
    session.add(make_employee())
    session.commit()

    with pytest.raises(IntegrityError, match=f"ck_employee_{field}"):
        session.execute(text(f"UPDATE employee SET {field} = 'x'"))


def test_work_email_is_unique_regardless_of_case(session: Session) -> None:
    session.add(make_employee(work_email="dana@example.com"))
    session.commit()

    duplicate = make_employee(work_email="Dana@Example.com")

    assert_rejected(session, duplicate, "uq_employee_work_email_lower")


def test_stale_update_is_rejected(session: Session) -> None:
    session.add(make_employee())
    session.commit()

    with Session(get_engine()) as first, Session(get_engine()) as second:
        # Two users open the same employee at the same version.
        first_copy = first.query(Employee).one()
        second_copy = second.query(Employee).one()

        first_copy.shifts_per_week = 5
        first.commit()

        second_copy.shifts_per_week = 2
        with pytest.raises(StaleDataError):
            second.commit()

    session.expire_all()
    saved = session.query(Employee).one()
    assert (saved.shifts_per_week, saved.version) == (5, 2)
