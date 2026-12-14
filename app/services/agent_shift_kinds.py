"""Actions on shifts that wait for approval: cancelling, hiding, deleting, unlinking (D22)."""

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Assignment, Employee, JointMission, ShiftDemand
from app.services.agent_kind import Arguments, Description, ImpossibleError, Kind, NoSuchThingError
from app.services.agent_planning_kinds import Id, _described, _get, _shift_line, _try
from app.services.people.permissions import require_manager
from app.services.rostering import missions, shifts


class ShiftArguments(Arguments):
    shift_id: Id


class CancelArguments(ShiftArguments):
    hide: bool = False


def _people_on(session: Session, shift: ShiftDemand) -> int:
    query = select(func.count()).select_from(Assignment)
    return session.scalar(query.where(Assignment.shift_demand_id == shift.id)) or 0


class CancelShift(Kind[CancelArguments]):
    name = "cancel_shift"
    arguments = CancelArguments

    def describe(
        self, session: Session, person: Employee, arguments: CancelArguments
    ) -> Description:
        require_manager(person)
        shift = _get(session, ShiftDemand, arguments.shift_id)
        if shift.cancelled_at is not None:
            raise ImpossibleError
        lines = [
            _shift_line(shift),
            f"המשמרת תבוטל, ו-{_people_on(session, shift)} משובצים ישוחררו ממנה.",
        ]
        if arguments.hide:
            lines.append("היא גם תוסר מהתוכנית השבועית.")
        return _described("ביטול משמרת", lines, f"{shift.id}", shift.version)

    def hold(self, session: Session, arguments: CancelArguments) -> None:
        session.get(ShiftDemand, arguments.shift_id, with_for_update=True)

    def run(self, session: Session, person: Employee, arguments: CancelArguments) -> None:
        shift = _get(session, ShiftDemand, arguments.shift_id)
        shifts.cancel_shift(session, person, shift)
        if arguments.hide:
            shifts.hide_shift(session, person, shift)


class HideShift(Kind[ShiftArguments]):
    name = "hide_shift"
    arguments = ShiftArguments

    def describe(
        self, session: Session, person: Employee, arguments: ShiftArguments
    ) -> Description:
        require_manager(person)
        shift = _get(session, ShiftDemand, arguments.shift_id)
        if shift.cancelled_at is None:
            raise ImpossibleError
        lines = [_shift_line(shift), "המשמרת המבוטלת תוסר מהתוכנית ומהפרסום."]
        return _described("הסתרת משמרת מבוטלת", lines, f"{shift.id}", shift.version)

    def hold(self, session: Session, arguments: ShiftArguments) -> None:
        session.get(ShiftDemand, arguments.shift_id, with_for_update=True)

    def run(self, session: Session, person: Employee, arguments: ShiftArguments) -> None:
        shift = _get(session, ShiftDemand, arguments.shift_id)
        _try(lambda: shifts.hide_shift(session, person, shift), shifts.ShiftNotCancelledError)


class DeleteShift(Kind[ShiftArguments]):
    name = "delete_shift"
    arguments = ShiftArguments

    def describe(
        self, session: Session, person: Employee, arguments: ShiftArguments
    ) -> Description:
        require_manager(person)
        shift = _get(session, ShiftDemand, arguments.shift_id)
        lines = [_shift_line(shift), "המשמרת תימחק. אפשר רק אם מעולם לא שובץ אליה אדם."]
        return _described("מחיקת משמרת", lines, f"{shift.id}", shift.version)

    def hold(self, session: Session, arguments: ShiftArguments) -> None:
        session.get(ShiftDemand, arguments.shift_id, with_for_update=True)

    def run(self, session: Session, person: Employee, arguments: ShiftArguments) -> None:
        shift = _get(session, ShiftDemand, arguments.shift_id)
        _try(lambda: shifts.delete_shift(session, person, shift), shifts.ShiftHasPeopleError)


class MissionArguments(Arguments):
    mission_id: Id


class UnlinkShifts(Kind[MissionArguments]):
    name = "unlink_shifts"
    arguments = MissionArguments

    def describe(
        self, session: Session, person: Employee, arguments: MissionArguments
    ) -> Description:
        require_manager(person)
        _get(session, JointMission, arguments.mission_id)
        query = select(ShiftDemand).where(ShiftDemand.joint_mission_id == arguments.mission_id)
        found = list(session.scalars(query.order_by(ShiftDemand.id)))
        if not found:
            raise NoSuchThingError
        lines = [_shift_line(shift) for shift in found]
        lines.append("שתי המשמרות יחזרו להיות נפרדות. מוביל משותף יוסר מהשנייה.")
        return _described("ניתוק משימה משותפת", lines, f"{found[0].id}", [s.id for s in found])

    def hold(self, session: Session, arguments: MissionArguments) -> None:
        session.get(JointMission, arguments.mission_id, with_for_update=True)

    def run(self, session: Session, person: Employee, arguments: MissionArguments) -> None:
        mission = _get(session, JointMission, arguments.mission_id)
        missions.unlink_shifts(session, person, mission)


SHIFT_KINDS: tuple[Kind[Any], ...] = (CancelShift(), HideShift(), DeleteShift(), UnlinkShifts())
