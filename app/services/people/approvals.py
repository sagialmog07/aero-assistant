"""A general manager's decision on a pending request."""

from app import local_time
from app.models import Absence, ApprovalStatus, Employee, VehicleKmUpdate
from app.services.people.permissions import require_manager


class AlreadyDecidedError(Exception):
    """The request was already approved or rejected."""


def decide(manager: Employee, request: Absence | VehicleKmUpdate, status: ApprovalStatus) -> None:
    require_manager(manager)
    if request.status != ApprovalStatus.PENDING:
        raise AlreadyDecidedError
    request.status = status
    request.decided_by_id = manager.id
    request.decided_at = local_time.now()
