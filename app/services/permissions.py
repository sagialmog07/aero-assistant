from app.models import Employee, PermissionRole


class NotAManagerError(Exception):
    """The action is allowed to general managers only."""


def require_manager(employee: Employee) -> None:
    """Allow general managers only. Being a shift manager gives no such permission."""
    if employee.permission_role != PermissionRole.MANAGER:
        raise NotAManagerError
