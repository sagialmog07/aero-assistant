from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.db import get_engine
from app.models import ShiftType
from tests.factories import TOOL_2C


def make_shift_type(**overrides: Any) -> ShiftType:
    fields: dict[str, Any] = {
        "name": "netz",
        "tool_id": TOOL_2C,
        "operators_required": 3,
        "technicians_required": 2,
    }
    return ShiftType(**(fields | overrides))


def assert_rejected(session: Session, shift_type: ShiftType, constraint: str) -> None:
    session.add(shift_type)
    # Matching the constraint name proves the row failed for the reason under test.
    with pytest.raises(IntegrityError, match=constraint):
        session.commit()


def test_saves_a_shift_type(session: Session) -> None:
    session.add(make_shift_type())
    session.commit()
    session.expire_all()

    saved = session.query(ShiftType).one()
    assert (saved.name, saved.tool_id) == ("netz", TOOL_2C)
    assert (saved.operators_required, saved.technicians_required) == (3, 2)
    assert saved.version == 1


def test_name_cannot_be_blank(session: Session) -> None:
    assert_rejected(session, make_shift_type(name="   "), "name_not_blank")


def test_name_is_unique_regardless_of_case(session: Session) -> None:
    session.add(make_shift_type(name="netz"))
    session.commit()

    assert_rejected(session, make_shift_type(name="Netz"), "uq_shift_type_name_lower")


@pytest.mark.parametrize("field", ["operators_required", "technicians_required"])
def test_crew_counts_include_at_least_the_lead(session: Session, field: str) -> None:
    assert_rejected(session, make_shift_type(**{field: 0}), f"{field}_at_least_one")


def test_database_rejects_an_unknown_tool(session: Session) -> None:
    session.add(make_shift_type())
    session.commit()

    # Raw SQL skips the Python checks, so this tests the database constraint itself.
    with pytest.raises(IntegrityError, match="fk_shift_type_tool_id_tool"):
        session.execute(text("UPDATE shift_type SET tool_id = 999"))


def test_stale_update_is_rejected(session: Session) -> None:
    session.add(make_shift_type())
    session.commit()

    with Session(get_engine()) as first, Session(get_engine()) as second:
        # Two users open the same shift type at the same version.
        first_copy = first.query(ShiftType).one()
        second_copy = second.query(ShiftType).one()

        first_copy.operators_required = 4
        first.commit()

        second_copy.operators_required = 2
        with pytest.raises(StaleDataError):
            second.commit()
