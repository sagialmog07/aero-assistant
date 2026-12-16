"""The feature's requests. General managers only."""

from fastapi import APIRouter, status
from pydantic import BaseModel

from app.api.deps import DatabaseSession, ManagerLogin
from app.api.errors import ApiError
from app.models import RosterSlot, ShiftDemand
from app.services.rostering.assignments import CancelledShiftError, SlotTakenError
from app.services.rostering.available import Candidate, Unavailable, find_candidates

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


class BusyReasonOut(BaseModel):
    # "constraint", "absence", "overlap", "short_rest" or "over_contract".
    kind: str
    text: str


class BusyCandidateOut(BaseModel):
    employee_id: int
    first_name: str
    last_name: str
    shifts_assigned: int
    contract_shifts: int
    reasons: list[BusyReasonOut]


# The whole lists come back: they cannot be longer than the department.
class CandidatesOut(BaseModel):
    # Free, nothing against them, best first.
    candidates: list[CandidateOut]
    # Fit the position but do not look free, with why: the manager may ring them.
    others: list[BusyCandidateOut]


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


def _other(found: Unavailable) -> BusyCandidateOut:
    return BusyCandidateOut(
        employee_id=found.employee.id,
        first_name=found.employee.first_name,
        last_name=found.employee.last_name,
        shifts_assigned=found.assigned,
        contract_shifts=found.contract,
        reasons=[BusyReasonOut(kind=reason.kind, text=reason.text) for reason in found.reasons],
    )


@router.get("/shifts/{shift_id}/positions/{slot_id}")
def candidates_for_position(
    shift_id: int, slot_id: int, login: ManagerLogin, database: DatabaseSession
) -> CandidatesOut:
    """Who the manager can talk to about a missing position: the free first, then the rest
    who fit, with why each does not look free.
    """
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
    return CandidatesOut(
        candidates=[_out(candidate) for candidate in found.free],
        others=[_other(other) for other in found.others],
    )
