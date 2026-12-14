"""Planning actions that remove or accept something, so they wait for approval (D22).

Every kind says in Hebrew, from the data as it is now, what would happen. Arguments are
ids and dates only.
"""

from collections.abc import Callable
from datetime import date, datetime
from typing import Annotated, Any

from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import local_time
from app.models import (
    Assignment,
    DayPreference,
    Employee,
    EmployeeConstraint,
    RosterDraft,
    RosterSlot,
    SchedulePriority,
    ShiftDemand,
)
from app.services.agent_kind import (
    Arguments,
    Description,
    ImpossibleError,
    Kind,
    NoSuchThingError,
    WeekArguments,
    fingerprint,
)
from app.services.people.permissions import (
    NotOwnerError,
    require_manager,
    require_owner_or_manager,
)
from app.services.planning import constraints, drafts, priorities, scheduling, shortfalls
from app.services.planning.weeks import DeadlinePassedError, WeekNotOpenError, require_open_weeks
from app.services.rostering import assignments, missions

Id = Annotated[int, Field(ge=1, le=2**31 - 1)]


def _when(moment: datetime) -> str:
    return f"{moment.astimezone(local_time.LOCAL_ZONE):%d.%m.%Y %H:%M}"


def _day(day: date) -> str:
    return f"{day:%d.%m.%Y}"


def _name(person: Employee) -> str:
    return f"{person.first_name} {person.last_name}"


def _get[Row](session: Session, model: type[Row], row_id: int) -> Row:
    row = session.get(model, row_id)
    if row is None:
        raise NoSuchThingError
    return row


def _shift_line(shift: ShiftDemand) -> str:
    return f"משמרת: {_when(shift.report_at)}, {shift.location}, {shift.tool.name}."


def _described(title: str, lines: list[str], subject: str, *facts: Any) -> Description:
    """The fingerprint covers what is shown and `facts`."""
    return Description(title, tuple(lines), fingerprint([title, lines, list(facts)]), subject)


def _try(change: Callable[[], object], *refusals: type[Exception]) -> None:
    try:
        change()
    except refusals:
        raise ImpossibleError from None


class PositionArguments(Arguments):
    shift_id: Id
    slot_id: Id
    employee_id: Id


class RemovePerson(Kind[PositionArguments]):
    name = "remove_person"
    arguments = PositionArguments

    def _found(self, session: Session, asked: PositionArguments) -> Assignment:
        found = session.scalar(
            select(Assignment).where(
                Assignment.shift_demand_id == asked.shift_id,
                Assignment.roster_slot_id == asked.slot_id,
                Assignment.employee_id == asked.employee_id,
            )
        )
        if found is None:
            raise NoSuchThingError
        return found

    def describe(
        self, session: Session, person: Employee, arguments: PositionArguments
    ) -> Description:
        require_manager(person)
        found = self._found(session, arguments)
        shift = session.get_one(ShiftDemand, found.shift_demand_id)
        who = session.get_one(Employee, found.employee_id)
        lines = [f"{_name(who)} יוסר מהמשמרת, והעמדה תוצג כחסרה.", _shift_line(shift)]
        shared = session.scalar(select(Assignment.id).where(Assignment.shared_with_id == found.id))
        if shared is not None:
            lines.append("גם ההובלה המשותפת במשמרת השנייה של המשימה תוסר.")
        return _described("הסרת אדם מהסידור", lines, f"{shift.id}", found.id)

    def hold(self, session: Session, arguments: PositionArguments) -> None:
        # The lock a manual change of this person takes.
        session.get(Employee, arguments.employee_id, with_for_update={"key_share": True})

    def run(self, session: Session, person: Employee, arguments: PositionArguments) -> None:
        assignments.unassign(session, person, self._found(session, arguments))


class ShareLead(Kind[PositionArguments]):
    """`employee_id` leads the other shift of the mission."""

    name = "share_lead"
    arguments = PositionArguments

    def _found(
        self, session: Session, asked: PositionArguments
    ) -> tuple[Assignment, RosterSlot, ShiftDemand]:
        slot = _get(session, RosterSlot, asked.slot_id)
        shift = _get(session, ShiftDemand, asked.shift_id)
        if slot.shift_demand_id != shift.id or shift.joint_mission_id is None:
            raise NoSuchThingError
        first = session.scalar(
            select(Assignment)
            .join(ShiftDemand, ShiftDemand.id == Assignment.shift_demand_id)
            .where(
                Assignment.employee_id == asked.employee_id,
                Assignment.shared_with_id.is_(None),
                ShiftDemand.id != shift.id,
                ShiftDemand.joint_mission_id == shift.joint_mission_id,
            )
        )
        if first is None:
            raise NoSuchThingError
        return first, slot, shift

    def describe(
        self, session: Session, person: Employee, arguments: PositionArguments
    ) -> Description:
        require_manager(person)
        first, _, shift = self._found(session, arguments)
        who = session.get_one(Employee, arguments.employee_id)
        lines = [f"{_name(who)} יוביל גם את המשמרת השנייה של המשימה.", _shift_line(shift)]
        return _described("אישור מוביל משותף", lines, f"{shift.id}", first.id)

    def hold(self, session: Session, arguments: PositionArguments) -> None:
        session.get(Employee, arguments.employee_id, with_for_update={"key_share": True})

    def run(self, session: Session, person: Employee, arguments: PositionArguments) -> None:
        first, slot, _ = self._found(session, arguments)
        _try(
            lambda: missions.share_lead(session, person, first, slot),
            missions.SharedLeadError,
            assignments.ConfirmationNeededError,
            assignments.CancelledShiftError,
            assignments.DeactivatedError,
            assignments.NotQualifiedError,
            assignments.OverlapError,
            assignments.SlotTakenError,
        )


class PriorityArguments(WeekArguments):
    priority_id: Id


class RemovePriority(Kind[PriorityArguments]):
    name = "remove_priority"
    arguments = PriorityArguments

    def describe(
        self, session: Session, person: Employee, arguments: PriorityArguments
    ) -> Description:
        require_manager(person)
        week = arguments.week_start
        found = next(
            (
                entry
                for entry in priorities.week_priorities(session, person, week)
                if entry.row.id == arguments.priority_id
            ),
            None,
        )
        if found is None:
            raise NoSuchThingError
        lines = [f"שבוע {_day(week)}."]
        if found.employee is not None:
            lines.append(f"עובד: {_name(found.employee)}.")
        if found.shift is not None:
            lines.append(_shift_line(found.shift))
        if found.row.day is not None:
            lines.append(f"יום: {_day(found.row.day)}.")
        return _described("מחיקת עדיפות שבועית", lines, week.isoformat(), found.row.id)

    def hold(self, session: Session, arguments: PriorityArguments) -> None:
        session.get(SchedulePriority, arguments.priority_id, with_for_update=True)

    def run(self, session: Session, person: Employee, arguments: PriorityArguments) -> None:
        priorities.remove(session, person, arguments.week_start, arguments.priority_id)


class DraftArguments(WeekArguments):
    draft_id: Id


def _draft(session: Session, person: Employee, asked: DraftArguments) -> RosterDraft:
    try:
        return drafts.find_draft(session, person, asked.week_start, asked.draft_id)
    except drafts.UnknownDraftError:
        raise NoSuchThingError from None


class DeleteDraft(Kind[DraftArguments]):
    name = "delete_draft"
    arguments = DraftArguments

    def describe(
        self, session: Session, person: Employee, arguments: DraftArguments
    ) -> Description:
        draft = _draft(session, person, arguments)
        lines = [f"טיוטה: {draft.name}.", f"שבוע {_day(arguments.week_start)}."]
        return _described("מחיקת טיוטה", lines, arguments.week_start.isoformat(), draft.id)

    def hold(self, session: Session, arguments: DraftArguments) -> None:
        session.get(RosterDraft, arguments.draft_id, with_for_update=True)

    def run(self, session: Session, person: Employee, arguments: DraftArguments) -> None:
        drafts.remove(session, person, arguments.week_start, arguments.draft_id)


class ApplyDraft(Kind[DraftArguments]):
    name = "apply_draft"
    arguments = DraftArguments

    def _preview(self, session: Session, person: Employee, asked: DraftArguments) -> drafts.Preview:
        _draft(session, person, asked)
        try:
            [preview] = drafts.preview(session, person, asked.week_start, [asked.draft_id])
        except scheduling.SchedulerBusyError:
            raise ImpossibleError from None
        return preview

    def describe(
        self, session: Session, person: Employee, arguments: DraftArguments
    ) -> Description:
        preview = self._preview(session, person, arguments)
        added = sum(placement.changed for placement in preview.placements)
        lines = [
            f"טיוטה: {preview.draft.name}. שבוע {_day(arguments.week_start)}.",
            f"יוסרו: {len(preview.removed)}. ישובצו: {added}. "
            f"יישארו חסרות: {len(preview.missing)}.",
        ]
        if preview.unavailable or preview.short_breaks:
            lines.append("יש אזהרות שדורשות אישור. את הטיוטה הזו אפשר להחיל רק במסך הטיוטות.")
        return _described(
            "החלת טיוטת שיבוץ", lines, arguments.week_start.isoformat(), preview.fingerprint
        )

    def hold(self, session: Session, arguments: DraftArguments) -> None:
        try:
            scheduling.take_scheduler_lock(session)
        except scheduling.SchedulerBusyError:
            raise ImpossibleError from None

    def run(self, session: Session, person: Employee, arguments: DraftArguments) -> None:
        preview = self._preview(session, person, arguments)
        _try(
            lambda: drafts.apply(
                session, person, arguments.week_start, arguments.draft_id, preview.fingerprint
            ),
            drafts.DraftOutdatedError,
            drafts.ConfirmationMissingError,
            scheduling.SchedulerBusyError,
            scheduling.RosterChangedError,
        )


class ShortfallArguments(WeekArguments):
    employee_id: Id


def _shortfall(
    session: Session, person: Employee, asked: ShortfallArguments
) -> shortfalls.Shortfall:
    for found in shortfalls.week_shortfalls(session, person, asked.week_start):
        if found.employee.id == asked.employee_id:
            return found
    raise NoSuchThingError


class ApproveShortfall(Kind[ShortfallArguments]):
    name = "approve_shortfall"
    arguments = ShortfallArguments

    def describe(
        self, session: Session, person: Employee, arguments: ShortfallArguments
    ) -> Description:
        found = _shortfall(session, person, arguments)
        lines = [
            f"{_name(found.employee)}, שבוע {_day(arguments.week_start)}.",
            f"משובץ ל-{found.held} משמרות מתוך {found.contract} בחוזה.",
        ]
        return _described(
            "אישור עובד מתחת לחוזה",
            lines,
            arguments.week_start.isoformat(),
            found.contract,
            list(found.assignment_ids),
        )

    def hold(self, session: Session, arguments: ShortfallArguments) -> None:
        session.get(Employee, arguments.employee_id, with_for_update={"key_share": True})

    def run(self, session: Session, person: Employee, arguments: ShortfallArguments) -> None:
        found = _shortfall(session, person, arguments)
        _try(
            lambda: shortfalls.approve(
                session,
                person,
                arguments.week_start,
                arguments.employee_id,
                contract=found.contract,
                assignment_ids=found.assignment_ids,
            ),
            shortfalls.ShortfallChangedError,
        )


class RemoveShortfallApproval(Kind[ShortfallArguments]):
    name = "remove_shortfall_approval"
    arguments = ShortfallArguments

    def describe(
        self, session: Session, person: Employee, arguments: ShortfallArguments
    ) -> Description:
        found = _shortfall(session, person, arguments)
        if found.approval is None:
            raise NoSuchThingError
        lines = [f"{_name(found.employee)}, שבוע {_day(arguments.week_start)}."]
        return _described(
            "ביטול אישור מתחת לחוזה", lines, arguments.week_start.isoformat(), found.employee.id
        )

    def hold(self, session: Session, arguments: ShortfallArguments) -> None:
        session.get(Employee, arguments.employee_id, with_for_update={"key_share": True})

    def run(self, session: Session, person: Employee, arguments: ShortfallArguments) -> None:
        shortfalls.remove_approval(session, person, arguments.week_start, arguments.employee_id)


class EntryArguments(Arguments):
    entry_id: Id


class DeleteEntry[Entry: (EmployeeConstraint, DayPreference)](Kind[EntryArguments]):
    """A constraint or a preferred day: the owner's own, or anyone's for a manager."""

    arguments = EntryArguments
    model: type[Entry]

    def __init__(self, name: str, model: type[Entry]) -> None:
        self.name = name
        self.model = model

    def _found(self, session: Session, person: Employee, asked: EntryArguments) -> Entry:
        entry = session.get(self.model, asked.entry_id)
        if entry is None:
            raise NoSuchThingError
        # Someone else's answers like a missing one.
        try:
            require_owner_or_manager(person, entry.employee_id)
        except NotOwnerError:
            raise NoSuchThingError from None
        return entry

    def describe(
        self, session: Session, person: Employee, arguments: EntryArguments
    ) -> Description:
        entry = self._found(session, person, arguments)
        owner = session.get_one(Employee, entry.employee_id)
        if isinstance(entry, EmployeeConstraint):
            title = "מחיקת אילוץ"
            when = f"{_when(entry.start_at)} – {_when(entry.end_at)}"
            weeks = local_time.weeks_touched(entry.start_at, entry.end_at)
        else:
            title = "מחיקת יום מועדף"
            when = _day(entry.day)
            weeks = [local_time.week_start_of(entry.day)]
        try:
            require_open_weeks(session, person, weeks)
        except (DeadlinePassedError, WeekNotOpenError):
            raise ImpossibleError from None
        lines = [f"{_name(owner)}: {when}."]
        return _described(title, lines, weeks[0].isoformat(), entry.id, entry.version)

    def hold(self, session: Session, arguments: EntryArguments) -> None:
        session.get(self.model, arguments.entry_id, with_for_update=True)

    def run(self, session: Session, person: Employee, arguments: EntryArguments) -> None:
        entry = self._found(session, person, arguments)
        _try(
            lambda: constraints.delete_entry(session, person, entry),
            constraints.ReplacedEntryError,
            DeadlinePassedError,
            WeekNotOpenError,
        )


PLANNING_KINDS: tuple[Kind[Any], ...] = (
    RemovePerson(),
    ShareLead(),
    RemovePriority(),
    DeleteDraft(),
    ApplyDraft(),
    ApproveShortfall(),
    RemoveShortfallApproval(),
    DeleteEntry("delete_constraint", EmployeeConstraint),
    DeleteEntry("delete_preference", DayPreference),
)
