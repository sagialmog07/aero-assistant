"""Saved rosters (D23): save, list, compare, apply and delete. General managers only."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, status
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app import local_time
from app.api.deps import DatabaseSession, ManagerLogin
from app.api.errors import ApiError
from app.api.inputs import Day, EmptyIsNone
from app.api.planning.scheduling import (
    BelowContractOut,
    MissingDriversOut,
    PersonOut,
    PlacementOut,
    person_out,
)
from app.models import (
    DRAFT_NAME_LENGTH,
    DRAFT_NOTE_LENGTH,
    Absence,
    Employee,
    JobRole,
    RosterDraft,
    RosterSlot,
    ShiftDemand,
)
from app.services.planning import drafts, roster_options, scheduling
from app.services.planning.weeks import NotAWeekStartError

router = APIRouter(tags=["managers"])


class SaveOption(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seed: int = Field(ge=0, le=scheduling.MAX_SEED)
    fingerprint: str = Field(pattern="^[0-9a-f]{64}$")


class SaveDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=DRAFT_NAME_LENGTH)
    ]
    note: Annotated[str, Field(max_length=DRAFT_NOTE_LENGTH), EmptyIsNone] | None = None
    # Empty: save the roster as it is. Otherwise the roster as this option would make it.
    option: SaveOption | None = None


class DraftOut(BaseModel):
    id: int
    week_start: Day
    name: str
    note: str | None
    created_by: PersonOut
    created_at: datetime


class DraftsOut(BaseModel):
    # Newest first. Empty once the week has ended.
    drafts: list[DraftOut]


class PreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    draft_ids: list[Annotated[int, Field(ge=1)]] = Field(
        min_length=1, max_length=drafts.MAX_COMPARED
    )


class DraftPlacementOut(PlacementOut):
    changed: bool  # differs from the roster as it is now


class PositionOut(BaseModel):
    shift_id: int
    job_role: JobRole
    position: int


class EmptyOut(PositionOut):
    slot_id: int


class RemovedOut(PositionOut):
    person: PersonOut


class BlockedOut(PositionOut):
    person: PersonOut
    reason: Literal[
        "deactivated",
        "not_qualified",
        "overlap",
        "position_gone",
        "shift_cancelled",
        "shift_started",
        "shared_lead_gone",
    ]


class UnavailableOut(BaseModel):
    shift_id: int
    person: PersonOut
    kind: Literal["constraint", "absence"]
    start_at: datetime
    end_at: datetime


class DraftBreakOut(BaseModel):
    shift_id: int
    person: PersonOut
    other_shift_id: int
    minutes: int
    level: Literal["red", "yellow"]


class PreviewOut(BaseModel):
    draft_id: int
    name: str
    # Send it back to apply exactly what is shown.
    fingerprint: str
    # The week's coming shifts as they would be.
    placements: list[DraftPlacementOut]
    missing: list[EmptyOut]
    # Who would be taken off a position.
    removed: list[RemovedOut]
    # Positions the draft filled that will stay empty.
    blocked: list[BlockedOut]
    # Appeared since the draft was saved, so applying asks to confirm them.
    unavailable: list[UnavailableOut]
    short_breaks: list[DraftBreakOut]
    below_contract: list[BelowContractOut]
    priorities_total: int
    priorities_met: int
    unmet_priority_ids: list[int]
    missing_drivers: list[MissingDriversOut]
    preferred_days_met: int


class PreviewsOut(BaseModel):
    previews: list[PreviewOut]


class ApplyDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fingerprint: str = Field(pattern="^[0-9a-f]{64}$")
    confirm_unavailable: bool = False
    confirm_short_break: bool = False
    worker_agreed: bool = False


class AppliedOut(BaseModel):
    removed: int
    added: int


def _local(moment: datetime) -> datetime:
    return moment.astimezone(local_time.LOCAL_ZONE)


def _draft(draft: RosterDraft, author: Employee) -> DraftOut:
    return DraftOut(
        id=draft.id,
        week_start=draft.week_start,
        name=draft.name,
        note=draft.note,
        created_by=person_out(author),
        created_at=_local(draft.created_at),
    )


def _empty(shift: ShiftDemand, slot: RosterSlot) -> EmptyOut:
    return EmptyOut(
        shift_id=shift.id, slot_id=slot.id, job_role=slot.job_role, position=slot.position
    )


def _preview(found: drafts.Preview) -> PreviewOut:
    unmet = [wish.row.id for wish in found.priorities if not wish.met]
    return PreviewOut(
        draft_id=found.draft.id,
        name=found.draft.name,
        fingerprint=found.fingerprint,
        placements=[
            DraftPlacementOut(
                shift_id=p.shift.id,
                slot_id=p.slot.id,
                job_role=p.slot.job_role,
                position=p.slot.position,
                person=person_out(p.employee),
                changed=p.changed,
            )
            for p in found.placements
        ],
        missing=[_empty(shift, slot) for shift, slot in found.missing],
        removed=[
            RemovedOut(
                shift_id=shift.id,
                job_role=slot.job_role,
                position=slot.position,
                person=person_out(person),
            )
            for shift, slot, person in found.removed
        ],
        blocked=[
            BlockedOut(
                shift_id=b.shift.id,
                job_role=JobRole(b.job_role),
                position=b.position,
                person=person_out(b.employee),
                reason=b.reason,
            )
            for b in found.blocked
        ],
        unavailable=[
            UnavailableOut(
                shift_id=u.shift.id,
                person=person_out(u.employee),
                kind="absence" if isinstance(u.entry, Absence) else "constraint",
                start_at=_local(u.entry.start_at),
                end_at=_local(u.entry.end_at),
            )
            for u in found.unavailable
        ],
        short_breaks=[
            DraftBreakOut(
                shift_id=b.shift.id,
                person=person_out(b.employee),
                other_shift_id=b.other.other_shift_id,
                minutes=int(b.other.length.total_seconds() // 60),
                level="red" if b.other.level == "red" else "yellow",
            )
            for b in found.short_breaks
        ],
        below_contract=[
            BelowContractOut(
                person=person_out(s.employee), held=s.held, contract=s.contract, reason=s.reason
            )
            for s in found.below_contract
        ],
        priorities_total=len(found.priorities),
        priorities_met=len(found.priorities) - len(unmet),
        unmet_priority_ids=unmet,
        missing_drivers=[
            MissingDriversOut(shift_id=w.shift_id, c1=w.c1, regular=w.regular)
            for w in found.missing_drivers
        ],
        preferred_days_met=found.preferred_days_met,
    )


# What the drafts service refuses, as the code the screen translates.
_REFUSALS: dict[type[Exception], tuple[int, str]] = {
    drafts.UnknownDraftError: (status.HTTP_404_NOT_FOUND, "not_found"),
    drafts.WeekOverError: (status.HTTP_409_CONFLICT, "week_over"),
    drafts.TooManyDraftsError: (status.HTTP_409_CONFLICT, "too_many_drafts"),
    drafts.NameTakenError: (status.HTTP_409_CONFLICT, "draft_name_taken"),
    drafts.DraftOutdatedError: (status.HTTP_409_CONFLICT, "draft_outdated"),
    drafts.ConfirmationMissingError: (status.HTTP_409_CONFLICT, "draft_needs_confirmation"),
    roster_options.OptionOutdatedError: (status.HTTP_409_CONFLICT, "option_outdated"),
    scheduling.SchedulerBusyError: (status.HTTP_409_CONFLICT, "schedule_running"),
    scheduling.RosterChangedError: (status.HTTP_409_CONFLICT, "roster_changed"),
    NotAWeekStartError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "not_a_week_start"),
}


@contextmanager
def _refusals() -> Iterator[None]:
    try:
        yield
    except tuple(_REFUSALS) as error:
        code, name = _REFUSALS[type(error)]
        raise ApiError(code, name) from None


@router.get("/weeks/{week_start}/drafts")
def list_drafts(week_start: Day, login: ManagerLogin, database: DatabaseSession) -> DraftsOut:
    with _refusals():
        found = drafts.week_drafts(database, login.employee, week_start)
    return DraftsOut(drafts=[_draft(draft, author) for draft, author in found])


@router.post("/weeks/{week_start}/drafts", status_code=status.HTTP_201_CREATED)
def save_draft(
    week_start: Day, body: SaveDraft, login: ManagerLogin, database: DatabaseSession
) -> DraftOut:
    """Keep the roster, or a generated option, under a name. The roster is not changed."""
    with _refusals():
        if body.option is None:
            draft = drafts.save_roster(database, login.employee, week_start, body.name, body.note)
        else:
            draft = drafts.save_option(
                database,
                login.employee,
                week_start,
                body.name,
                body.note,
                seed=body.option.seed,
                fingerprint=body.option.fingerprint,
            )
    result = _draft(draft, login.employee)
    database.commit()
    return result


@router.post("/weeks/{week_start}/drafts/preview")
def preview_drafts(
    week_start: Day, body: PreviewRequest, login: ManagerLogin, database: DatabaseSession
) -> PreviewsOut:
    """What applying each draft would give, to compare. Nothing is saved."""
    with _refusals():
        found = drafts.preview(database, login.employee, week_start, body.draft_ids)
        result = PreviewsOut(previews=[_preview(entry) for entry in found])
    return result  # never committed


@router.post("/weeks/{week_start}/drafts/{draft_id}/apply")
def apply_draft(
    week_start: Day,
    draft_id: int,
    body: ApplyDraft,
    login: ManagerLogin,
    database: DatabaseSession,
) -> AppliedOut:
    """Make the week as the draft has it, exactly as previewed."""
    with _refusals():
        removed, added = drafts.apply(
            database,
            login.employee,
            week_start,
            draft_id,
            body.fingerprint,
            confirm_unavailable=body.confirm_unavailable,
            confirm_short_break=body.confirm_short_break,
            worker_agreed=body.worker_agreed,
        )
    database.commit()
    return AppliedOut(removed=removed, added=added)


@router.delete("/weeks/{week_start}/drafts/{draft_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_draft(
    week_start: Day, draft_id: int, login: ManagerLogin, database: DatabaseSession
) -> None:
    with _refusals():
        drafts.remove(database, login.employee, week_start, draft_id)
    database.commit()
