"""Deleting settings, cancelling requests and approving a swap: they wait for approval (D22).

Every kind says in Hebrew, from the data as it is now, what would happen. Arguments are
ids only.
"""

from collections.abc import Callable
from typing import Any

from sqlalchemy.orm import Session

from app.models import (
    Absence,
    CalendarEvent,
    Employee,
    ShiftDemand,
    ShiftType,
    Site,
    SwapRequest,
    Tool,
    Vehicle,
)
from app.services import calendar, vehicles
from app.services import tools as tool_rules
from app.services.agent_kind import Arguments, Description, ImpossibleError, Kind, NoSuchThingError
from app.services.agent_planning_kinds import Id, _described, _get, _name, _shift_line, _try, _when
from app.services.people.permissions import require_manager, require_owner_or_manager
from app.services.rostering import assignments, shift_types, sites, swaps


class RecordArguments(Arguments):
    record_id: Id


class _Delete[Row: (ShiftType, Site, Tool, Vehicle, CalendarEvent)](Kind[RecordArguments]):
    """A general manager removing one setting. `words` says what that does."""

    arguments = RecordArguments

    def __init__(
        self,
        name: str,
        model: type[Row],
        title: str,
        words: str,
        remove: Callable[[Session, Employee, Row], object],
    ) -> None:
        self.name = name
        self._model: type[Row] = model
        self._title = title
        self._words = words
        self._remove: Callable[[Session, Employee, Row], object] = remove

    def describe(
        self, session: Session, person: Employee, arguments: RecordArguments
    ) -> Description:
        require_manager(person)
        row = _get(session, self._model, arguments.record_id)
        if getattr(row, "retired_at", None) is not None:
            raise ImpossibleError
        label = row.title if isinstance(row, CalendarEvent) else row.name
        lines = [f"{label}.", self._words]
        version = getattr(row, "version", None)
        return _described(self._title, lines, f"{arguments.record_id}", version)

    def hold(self, session: Session, arguments: RecordArguments) -> None:
        session.get(self._model, arguments.record_id, with_for_update=True)

    def run(self, session: Session, person: Employee, arguments: RecordArguments) -> None:
        self._remove(session, person, _get(session, self._model, arguments.record_id))


class CancelAbsence(Kind[RecordArguments]):
    name = "cancel_absence"
    arguments = RecordArguments

    def describe(
        self, session: Session, person: Employee, arguments: RecordArguments
    ) -> Description:
        absence = session.get(Absence, arguments.record_id)
        # Somebody else's is not there, for a worker.
        if absence is None or (
            absence.employee_id != person.id and person.permission_role.value != "manager"
        ):
            raise NoSuchThingError
        require_owner_or_manager(person, absence.employee_id)
        owner = session.get_one(Employee, absence.employee_id)
        lines = [
            f"ההיעדרות של {_name(owner)} תבוטל.",
            f"{_when(absence.start_at)} עד {_when(absence.end_at)}.",
        ]
        return _described("ביטול היעדרות", lines, f"{absence.id}", absence.version)

    def hold(self, session: Session, arguments: RecordArguments) -> None:
        session.get(Absence, arguments.record_id, with_for_update=True)

    def run(self, session: Session, person: Employee, arguments: RecordArguments) -> None:
        absence = _get(session, Absence, arguments.record_id)
        _try(
            lambda: calendar.cancel_absence(session, person, absence),
            calendar.AbsenceStartedError,
        )


def _swap(session: Session, request_id: int) -> tuple[SwapRequest, ShiftDemand]:
    request = next((r for r in swaps.open_requests(session) if r.id == request_id), None)
    if request is None:
        raise NoSuchThingError
    return request, session.get_one(ShiftDemand, request.shift_demand_id)


class _OwnSwap(Kind[RecordArguments]):
    arguments = RecordArguments

    def hold(self, session: Session, arguments: RecordArguments) -> None:
        session.get(SwapRequest, arguments.record_id, with_for_update=True)


class WithdrawSwap(_OwnSwap):
    name = "withdraw_swap"

    def describe(
        self, session: Session, person: Employee, arguments: RecordArguments
    ) -> Description:
        request, shift = _swap(session, arguments.record_id)
        if request.requester_id != person.id:
            raise NoSuchThingError
        lines = [_shift_line(shift), "בקשת ההחלפה תבוטל, והמשמרת נשארת שלך."]
        return _described("ביטול בקשת החלפה", lines, f"{shift.id}", request.id)

    def run(self, session: Session, person: Employee, arguments: RecordArguments) -> None:
        swaps.withdraw(session, person, arguments.record_id)


class StepBackFromSwap(_OwnSwap):
    name = "step_back_from_swap"

    def describe(
        self, session: Session, person: Employee, arguments: RecordArguments
    ) -> Description:
        request, shift = _swap(session, arguments.record_id)
        if person not in swaps.volunteers_of(session, request):
            raise NoSuchThingError
        lines = [_shift_line(shift), "ההתנדבות שלך להחלפה תבוטל."]
        return _described("ביטול התנדבות", lines, f"{shift.id}", request.id)

    def run(self, session: Session, person: Employee, arguments: RecordArguments) -> None:
        swaps.step_back(session, person, arguments.record_id)


class SwapArguments(RecordArguments):
    replacement_id: Id


class ApproveSwap(Kind[SwapArguments]):
    """No confirmation of a warning is sent: a swap that needs one is approved on screen."""

    name = "approve_swap"
    arguments = SwapArguments

    def describe(self, session: Session, person: Employee, arguments: SwapArguments) -> Description:
        require_manager(person)
        request, shift = _swap(session, arguments.record_id)
        volunteers = swaps.volunteers_of(session, request)
        chosen = next((v for v in volunteers if v.id == arguments.replacement_id), None)
        if chosen is None:
            raise ImpossibleError
        requester = session.get_one(Employee, request.requester_id)
        lines = [_shift_line(shift), f"{_name(chosen)} יחליף את {_name(requester)}."]
        return _described("אישור החלפה", lines, f"{shift.id}", request.id, chosen.id)

    def hold(self, session: Session, arguments: SwapArguments) -> None:
        session.get(SwapRequest, arguments.record_id, with_for_update=True)

    def run(self, session: Session, person: Employee, arguments: SwapArguments) -> None:
        _try(
            lambda: swaps.approve(session, person, arguments.record_id, arguments.replacement_id),
            swaps.SwapClosedError,
            swaps.SharedLeadError,
            swaps.NotAVolunteerError,
            assignments.NotQualifiedError,
            assignments.CancelledShiftError,
            assignments.DeactivatedError,
            assignments.OverlapError,
            assignments.ConfirmationNeededError,
            assignments.SlotTakenError,
        )


RECORD_KINDS: tuple[Kind[Any], ...] = (
    _Delete(
        "delete_shift_type",
        ShiftType,
        "מחיקת סוג משמרת",
        "סוג המשמרת יימחק. משמרות שנוצרו ממנו נשארות.",
        shift_types.delete_type,
    ),
    _Delete(
        "retire_site",
        Site,
        "הוצאת אתר משימוש",
        "אי אפשר יהיה לבחור בו. משמרות שכבר בחרו בו נשארות.",
        lambda s, me, row: sites.retire(s, me, row, version=row.version),
    ),
    _Delete(
        "retire_tool",
        Tool,
        "הוצאת כלי משימוש",
        "אי אפשר יהיה לפתוח איתו משמרות חדשות.",
        lambda s, me, row: tool_rules.retire(s, me, row, version=row.version),
    ),
    _Delete(
        "retire_vehicle",
        Vehicle,
        "הוצאת רכב משימוש",
        "הרכב יוסר מכל המשמרות הקרובות שבהן הוא מופיע.",
        lambda s, me, row: vehicles.retire(s, me, row, version=row.version),
    ),
    _Delete(
        "delete_event",
        CalendarEvent,
        "מחיקת אירוע",
        "האירוע יימחק מהיומן, וכולם יקבלו על כך הודעה.",
        calendar.delete_event,
    ),
    CancelAbsence(),
    WithdrawSwap(),
    StepBackFromSwap(),
    ApproveSwap(),
)
