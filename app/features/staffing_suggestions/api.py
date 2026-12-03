"""The feature's requests. General managers only."""

from fastapi import APIRouter, status
from pydantic import BaseModel

from app.api.deps import DatabaseSession, ManagerLogin
from app.api.errors import ApiError
from app.features.staffing_suggestions.candidates import Candidate, find_candidates
from app.models import RosterSlot, ShiftDemand
from app.services.assignments import CancelledShiftError, SlotTakenError

router = APIRouter(prefix="/staffing-suggestions", tags=["managers"])


class CandidateOut(BaseModel):
    employee_id: int
    first_name: str
    last_name: str
    shifts_assigned: int
    shifts_wanted: int
    below_wanted: bool
    preferred_day: bool
    short_break: bool


# The whole list comes back: it cannot be longer than the department.
class CandidatesOut(BaseModel):
    candidates: list[CandidateOut]


def _out(candidate: Candidate) -> CandidateOut:
    return CandidateOut(
        employee_id=candidate.employee.id,
        first_name=candidate.employee.first_name,
        last_name=candidate.employee.last_name,
        shifts_assigned=candidate.assigned,
        shifts_wanted=candidate.wanted,
        below_wanted=candidate.below_wanted,
        preferred_day=candidate.preferred_day,
        short_break=candidate.short_break,
    )


@router.get("/shifts/{shift_id}/positions/{slot_id}")
def candidates_for_position(
    shift_id: int, slot_id: int, login: ManagerLogin, database: DatabaseSession
) -> CandidatesOut:
    """Who the manager can talk to about a missing position, best first."""
    shift = database.get(ShiftDemand, shift_id)
    slot = database.get(RosterSlot, slot_id)
    if shift is None or slot is None or slot.shift_demand_id != shift.id:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found")
    try:
        found = find_candidates(database, login.employee, shift, slot)
    except CancelledShiftError:
        raise ApiError(status.HTTP_409_CONFLICT, "shift_cancelled") from None
    except SlotTakenError:
        raise ApiError(status.HTTP_409_CONFLICT, "position_taken") from None
    return CandidatesOut(candidates=[_out(candidate) for candidate in found])
