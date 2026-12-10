"""The shift requests (general managers). `requests.py` is registered before
`positions.py`, which keeps the order of the requests in the API description.
"""

from fastapi import APIRouter

from app.api.rostering.shifts import positions, requests
from app.api.rostering.shifts.common import ASSIGNMENT_REFUSALS, assignment_refusal
from app.api.rostering.shifts.shapes import PersonOut, ShiftOut, shifts_out

router = APIRouter(tags=["managers"])
router.include_router(requests.router)
router.include_router(positions.router)

__all__ = [
    "ASSIGNMENT_REFUSALS",
    "PersonOut",
    "ShiftOut",
    "assignment_refusal",
    "router",
    "shifts_out",
]
