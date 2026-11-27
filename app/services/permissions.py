from app.models import Employee, PermissionRole


class NotAManagerError(Exception):
    """The action is allowed to managers only."""


def require_manager(employee: Employee) -> None:
    if employee.permission_role != PermissionRole.MANAGER:
        raise NotAManagerError
