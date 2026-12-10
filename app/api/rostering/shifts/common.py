"""Shared by the shift requests: finding the shift, and why a person cannot be put on it."""

from fastapi import status
from sqlalchemy.orm import Session

from app.api.errors import ApiError
from app.api.rostering.shifts.shapes import break_out, conflict_out
from app.models import (
    ShiftDemand,
)
from app.services.rostering import (
    assignments,
)


def not_found() -> ApiError:
    return ApiError(status.HTTP_404_NOT_FOUND, "not_found")


def find_shift(database: Session, shift_id: int, version: int | None = None) -> ShiftDemand:
    shift = database.get(ShiftDemand, shift_id)
    if shift is None:
        raise not_found()
    if version is not None and shift.version != version:
        raise ApiError(status.HTTP_409_CONFLICT, "stale_data")
    return shift


def _needs_confirmation(error: assignments.ConfirmationNeededError) -> ApiError:
    """Every warning at once, so that the manager confirms with the whole picture."""
    return ApiError(
        status.HTTP_409_CONFLICT,
        "needs_confirmation",
        {
            "conflicts": [conflict_out(entry).model_dump(mode="json") for entry in error.conflicts],
            "short_breaks": [break_out(found).model_dump() for found in error.short_breaks],
        },
    )


def assignment_refusal(error: Exception) -> ApiError:
    if isinstance(error, assignments.ConfirmationNeededError):
        return _needs_confirmation(error)
    if isinstance(error, assignments.CancelledShiftError):
        return ApiError(status.HTTP_409_CONFLICT, "shift_cancelled")
    if isinstance(error, assignments.DeactivatedError):
        return ApiError(status.HTTP_409_CONFLICT, "employee_deactivated")
    if isinstance(error, assignments.NotQualifiedError):
        return ApiError(status.HTTP_409_CONFLICT, "not_qualified")
    if isinstance(error, assignments.OverlapError):
        return ApiError(status.HTTP_409_CONFLICT, "overlap")
    return ApiError(status.HTTP_409_CONFLICT, "position_taken")


ASSIGNMENT_REFUSALS = (
    assignments.ConfirmationNeededError,
    assignments.CancelledShiftError,
    assignments.DeactivatedError,
    assignments.NotQualifiedError,
    assignments.OverlapError,
    assignments.SlotTakenError,
)
