from app.models import Employee, PermissionRole


class NotAManagerError(Exception):
    """The action is allowed to general managers only."""


class NotOwnerError(Exception):
    """The action is allowed to the record's owner and to general managers only."""


def require_owner_or_manager(actor: Employee, owner_id: int) -> None:
    if actor.id != owner_id and actor.permission_role != PermissionRole.MANAGER:
        raise NotOwnerError


def require_manager(employee: Employee) -> None:
    """Allow general managers only. Being a shift manager gives no such permission."""
    if employee.permission_role != PermissionRole.MANAGER:
        raise NotAManagerError
