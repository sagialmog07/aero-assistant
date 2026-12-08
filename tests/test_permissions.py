"""A general manager and a shift manager are different things.

`permission_role` says who may manage the system. `is_shift_manager` says who may lead
a shift in the field. A person can be either, both or neither.
"""

import pytest

from app.models import PermissionRole
from app.services.people.permissions import NotAManagerError, require_manager
from tests.factories import make_employee


def test_a_shift_manager_is_not_a_general_manager() -> None:
    shift_manager = make_employee(is_shift_manager=True)

    with pytest.raises(NotAManagerError):
        require_manager(shift_manager)


def test_a_general_manager_need_not_be_a_shift_manager() -> None:
    manager = make_employee(permission_role=PermissionRole.MANAGER, is_operator=False)

    require_manager(manager)

    assert not manager.is_shift_manager
