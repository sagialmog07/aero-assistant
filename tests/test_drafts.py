"""Saved rosters: what applying one does, what it carries over, and what it asks about
again (`app/services/planning/drafts.py`, D23).
"""

from collections.abc import Callable
from datetime import datetime, timedelta

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models import (
    Assignment,
    AuditEntry,
    Employee,
    JobRole,
    JointMission,
    Notification,
    PermissionRole,
    RosterDraft,
    RosterSlot,
    ShiftDemand,
    Tool,
)
from app.services import cleanup
from app.services.people.permissions import NotAManagerError
from app.services.planning import constraints, drafts, publication, roster_options, shortfalls
from app.services.rostering import assignments, missions, shifts
from tests.factories import TOOL_2C, TOOL_3B
from tests.test_roster_options import leads, seeds
from tests.test_scheduling import MONDAY, WEEK, add_person, add_shift, roster


@pytest.fixture(autouse=True)
def clock(set_now: Callable[[datetime], None]) -> None:
    pass  # the default "now"


@pytest.fixture
def boss(session: Session) -> Employee:
    return add_person(
        session,
        "boss",
        permission_role=PermissionRole.MANAGER,
        is_operator=False,
        operator_2c=False,
    )


def lead_slot(shift: ShiftDemand) -> RosterSlot:
    return next(s for s in shift.slots if s.job_role == JobRole.OPERATOR and s.position == 1)


def put(session: Session, boss: Employee, shift: ShiftDemand, person: Employee) -> Assignment:
    return assignments.assign(
        session,
        boss,
        lead_slot(shift),
        person,
        confirm_unavailable=True,
        confirm_short_break=True,
        worker_agreed=True,
    )


def take_off(session: Session, boss: Employee, shift: ShiftDemand) -> None:
    found = session.scalars(
        select(Assignment).where(Assignment.roster_slot_id == lead_slot(shift).id)
    ).one()
    assignments.unassign(session, boss, found)


def save(session: Session, boss: Employee, name: str = "a") -> RosterDraft:
    return drafts.save_roster(session, boss, WEEK, name, None)


def look(session: Session, boss: Employee, draft: RosterDraft) -> drafts.Preview:
    [found] = drafts.preview(session, boss, WEEK, [draft.id])
    return found


def use(session: Session, boss: Employee, draft: RosterDraft, **confirm: bool) -> tuple[int, int]:
    fingerprint = look(session, boss, draft).fingerprint
    return drafts.apply(session, boss, WEEK, draft.id, fingerprint, **confirm)


def who(session: Session, shift: ShiftDemand) -> int | None:
    return roster(session).get((shift.id, "operator", 1))


def test_applying_brings_the_saved_roster_back(session: Session, boss: Employee) -> None:
    avi, ben = leads(session, "avi", "ben")
    shift = add_shift(session, boss)
    put(session, boss, shift, avi)
    draft = save(session, boss)
    take_off(session, boss, shift)
    put(session, boss, shift, ben)

    seen = look(session, boss, draft)
    assert [(p.employee.id, p.changed) for p in seen.placements] == [(avi.id, True)]
    assert [person.id for _, _, person in seen.removed] == [ben.id]
    assert who(session, shift) == ben.id  # looking changes nothing

    assert use(session, boss, draft) == (1, 1)

    assert who(session, shift) == avi.id
    actions = [e.action for e in session.scalars(select(AuditEntry).order_by(AuditEntry.id))]
    assert actions[-3:] == ["roster_removed", "roster_assigned", "draft_applied"]


def test_an_empty_position_in_the_draft_empties_it_and_a_new_shift_is_left_alone(
    session: Session, boss: Employee
) -> None:
    avi, ben = leads(session, "avi", "ben")
    shift = add_shift(session, boss)
    draft = save(session, boss)
    put(session, boss, shift, avi)
    later = add_shift(session, boss, MONDAY + timedelta(days=2))
    put(session, boss, later, ben)

    assert use(session, boss, draft) == (1, 0)

    assert (who(session, shift), who(session, later)) == (None, ben.id)


def test_an_option_can_be_saved_without_applying_it(session: Session, boss: Employee) -> None:
    leads(session, "avi", "ben", "gal")
    shift = add_shift(session, boss)
    chosen = roster_options.generate(session, boss, WEEK, new_seed=seeds()).options[1]

    draft = drafts.save_option(
        session, boss, WEEK, "second", "why", seed=chosen.seed, fingerprint=chosen.fingerprint
    )

    assert roster(session) == {}
    use(session, boss, draft)
    assert who(session, shift) == chosen.placements[0].employee.id


def test_an_option_that_no_longer_comes_out_is_not_saved(session: Session, boss: Employee) -> None:
    leads(session, "avi")
    add_shift(session, boss)

    with pytest.raises(roster_options.OptionOutdatedError):
        drafts.save_option(session, boss, WEEK, "x", None, seed=1, fingerprint="0" * 64)

    assert session.scalar(select(func.count()).select_from(RosterDraft)) == 0


@pytest.mark.parametrize(
    "what", ["deactivated", "not_qualified", "overlap", "position_gone", "shift_cancelled"]
)
def test_what_is_never_allowed_stays_empty_and_is_listed(
    session: Session, boss: Employee, what: str
) -> None:
    [avi] = leads(session, "avi")
    shift = add_shift(session, boss)
    put(session, boss, shift, avi)
    draft = save(session, boss)
    take_off(session, boss, shift)
    if what == "deactivated":
        avi.deactivated_at = MONDAY - timedelta(days=20)
        avi.deactivated_by_id = boss.id
    elif what == "not_qualified":
        avi.is_shift_manager = False
    elif what == "overlap":
        put(session, boss, add_shift(session, boss, MONDAY + timedelta(hours=2)), avi)
    elif what == "position_gone":
        session.execute(delete(RosterSlot).where(RosterSlot.id == lead_slot(shift).id))
        session.expire(shift)
    else:
        shifts.cancel_shift(session, boss, shift, shifts.CancelLabel.CANCELLED, "סיבה")
    session.flush()

    seen = look(session, boss, draft)

    assert [(b.employee.id, b.reason) for b in seen.blocked] == [(avi.id, what)]
    assert use(session, boss, draft) == (0, 0)
    assert who(session, shift) is None


def constrain(session: Session, boss: Employee, person: Employee, shift: ShiftDemand) -> int:
    return constraints.add_constraint(
        session,
        boss,
        employee_id=person.id,
        start_at=shift.report_at,
        end_at=shift.end_at,
        reason="family",
    ).id


def test_a_constraint_accepted_before_saving_is_carried_over(
    session: Session, boss: Employee
) -> None:
    [avi] = leads(session, "avi")
    shift = add_shift(session, boss)
    constrain(session, boss, avi, shift)
    put(session, boss, shift, avi)
    draft = save(session, boss)
    take_off(session, boss, shift)

    assert look(session, boss, draft).unavailable == []
    assert use(session, boss, draft) == (0, 1)


def test_a_constraint_that_appeared_since_needs_confirming(
    session: Session, boss: Employee
) -> None:
    [avi] = leads(session, "avi")
    shift = add_shift(session, boss)
    put(session, boss, shift, avi)
    draft = save(session, boss)
    take_off(session, boss, shift)
    constrain(session, boss, avi, shift)
    assert [u.employee.id for u in look(session, boss, draft).unavailable] == [avi.id]

    with pytest.raises(drafts.ConfirmationMissingError):
        use(session, boss, draft)
    assert who(session, shift) is None

    use(session, boss, draft, confirm_unavailable=True)
    assert who(session, shift) == avi.id


def test_a_short_break_that_appeared_since_needs_the_workers_agreement(
    session: Session, boss: Employee
) -> None:
    [avi] = leads(session, "avi")
    shift = add_shift(session, boss)
    put(session, boss, shift, avi)
    draft = save(session, boss)
    take_off(session, boss, shift)
    # Added after saving, eight hours after the first one ends.
    put(session, boss, add_shift(session, boss, MONDAY + timedelta(hours=16)), avi)
    seen = look(session, boss, draft)
    assert [(b.employee.id, b.other.level) for b in seen.short_breaks] == [(avi.id, "yellow")]

    for confirm in ({}, {"confirm_short_break": True}, {"worker_agreed": True}):
        with pytest.raises(drafts.ConfirmationMissingError):
            use(session, boss, draft, **confirm)

    use(session, boss, draft, confirm_short_break=True, worker_agreed=True)
    assert who(session, shift) == avi.id
    actions = [e.action for e in session.scalars(select(AuditEntry).order_by(AuditEntry.id))]
    assert actions[-2:] == ["short_break_approved", "draft_applied"]


def test_a_short_break_accepted_before_saving_is_carried_over(
    session: Session, boss: Employee
) -> None:
    [avi] = leads(session, "avi")
    first = add_shift(session, boss)
    second = add_shift(session, boss, MONDAY + timedelta(hours=16))
    put(session, boss, first, avi)
    put(session, boss, second, avi)
    draft = save(session, boss)
    take_off(session, boss, first)
    take_off(session, boss, second)

    assert look(session, boss, draft).short_breaks == []
    assert use(session, boss, draft) == (0, 2)


def mission(session: Session, boss: Employee) -> tuple[ShiftDemand, ShiftDemand, Employee]:
    avi = add_person(session, "avi", is_shift_manager=True, operator_3b=True)
    made = [
        shifts.create_shift(
            session,
            boss,
            location="base",
            report_at=MONDAY,
            takeoff_at=MONDAY,
            landing_at=MONDAY + timedelta(hours=8),
            end_at=MONDAY + timedelta(hours=8),
            tool=session.get_one(Tool, tool),
            operators=1,
            technicians=1,
        )
        for tool in (TOOL_2C, TOOL_3B)
    ]
    missions.link_shifts(session, boss, made[0], made[1])
    first = put(session, boss, made[0], avi)
    missions.share_lead(session, boss, first, lead_slot(made[1]))
    return made[0], made[1], avi


def test_a_shared_lead_comes_back_with_its_approval(session: Session, boss: Employee) -> None:
    first, second, avi = mission(session, boss)
    approved = session.scalars(
        select(Assignment).where(Assignment.shared_with_id.is_not(None))
    ).one()
    when = approved.approved_at
    draft = save(session, boss)
    take_off(session, boss, first)  # removes the shared one with it
    assert roster(session) == {}

    use(session, boss, draft)

    assert (who(session, first), who(session, second)) == (avi.id, avi.id)
    again = session.scalars(select(Assignment).where(Assignment.shared_with_id.is_not(None))).one()
    assert (again.approved_by_id, again.approved_at) == (boss.id, when)


def test_an_unchanged_shared_lead_is_not_touched(session: Session, boss: Employee) -> None:
    mission(session, boss)
    draft = save(session, boss)

    seen = look(session, boss, draft)

    assert (seen.removed, seen.blocked, [p.changed for p in seen.placements]) == (
        [],
        [],
        [False, False],
    )
    assert use(session, boss, draft) == (0, 0)


def test_a_shared_lead_needs_its_mission(session: Session, boss: Employee) -> None:
    first, second, avi = mission(session, boss)
    draft = save(session, boss)
    take_off(session, boss, first)
    assert first.joint_mission_id is not None
    missions.unlink_shifts(session, boss, session.get_one(JointMission, first.joint_mission_id))

    seen = look(session, boss, draft)

    assert [b.reason for b in seen.blocked] == ["shared_lead_gone"]
    use(session, boss, draft)
    assert (who(session, first), who(session, second)) == (avi.id, None)


def test_only_what_was_shown_is_applied(session: Session, boss: Employee) -> None:
    avi, ben = leads(session, "avi", "ben")
    shift = add_shift(session, boss)
    put(session, boss, shift, avi)
    draft = save(session, boss)
    take_off(session, boss, shift)
    shown = look(session, boss, draft).fingerprint
    put(session, boss, shift, ben)

    with pytest.raises(drafts.DraftOutdatedError):
        drafts.apply(session, boss, WEEK, draft.id, shown)

    assert who(session, shift) == ben.id


def test_a_draft_is_measured_like_an_option(session: Session, boss: Employee) -> None:
    avi, ben = leads(session, "avi", "ben")
    shift = add_shift(session, boss)
    put(session, boss, shift, avi)
    constraints.add_preference(session, boss, employee_id=avi.id, day=MONDAY.date())
    draft = save(session, boss)
    take_off(session, boss, shift)

    seen = look(session, boss, draft)

    assert seen.preferred_days_met == 1
    # As the week would be with the draft applied: avi has their one shift, ben none.
    assert [(e.employee.id, e.held) for e in seen.below_contract] == [(ben.id, 0)]
    assert [slot.job_role for _, slot in seen.missing] == [JobRole.TECHNICIAN]


def test_after_publication_the_people_moved_are_told(session: Session, boss: Employee) -> None:
    avi, ben = leads(session, "avi", "ben")
    shift = add_shift(session, boss)
    put(session, boss, shift, avi)
    draft = save(session, boss)
    take_off(session, boss, shift)
    put(session, boss, shift, ben)
    for entry in shortfalls.week_shortfalls(session, boss, WEEK):
        shortfalls.approve(
            session,
            boss,
            WEEK,
            entry.employee.id,
            contract=entry.contract,
            assignment_ids=entry.assignment_ids,
        )
    publication.publish_week(session, boss, WEEK)
    session.execute(delete(Notification))

    use(session, boss, draft)

    told = set(session.scalars(select(Notification.employee_id)))
    assert told == {avi.id, ben.id}


def test_names_are_unique_in_a_week_and_drafts_are_counted(
    session: Session, boss: Employee, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_shift(session, boss)
    save(session, boss, "Plan")
    with pytest.raises(drafts.NameTakenError):
        save(session, boss, "plan")
    monkeypatch.setattr(drafts, "MAX_DRAFTS", 2)
    save(session, boss, "other")

    with pytest.raises(drafts.TooManyDraftsError):
        save(session, boss, "third")


def test_drafts_end_with_their_week(
    session: Session, boss: Employee, set_now: Callable[[datetime], None]
) -> None:
    add_shift(session, boss)
    draft = save(session, boss)
    set_now(MONDAY + timedelta(days=5))  # Saturday, still the week
    assert cleanup.remove_old_data(session)["drafts of ended weeks"] == 0
    assert len(drafts.week_drafts(session, boss, WEEK)) == 1

    set_now(MONDAY + timedelta(days=6))  # Sunday

    assert drafts.week_drafts(session, boss, WEEK) == []
    with pytest.raises(drafts.UnknownDraftError):
        drafts.find_draft(session, boss, WEEK, draft.id)
    with pytest.raises(drafts.WeekOverError):
        save(session, boss, "late")
    assert cleanup.remove_old_data(session)["drafts of ended weeks"] == 1


def test_a_draft_belongs_to_its_week(session: Session, boss: Employee) -> None:
    add_shift(session, boss)
    draft = save(session, boss)

    with pytest.raises(drafts.UnknownDraftError):
        drafts.find_draft(session, boss, WEEK + timedelta(days=7), draft.id)


def test_only_a_general_manager(session: Session, boss: Employee) -> None:
    [avi] = leads(session, "avi")
    add_shift(session, boss)
    draft = save(session, boss)

    with pytest.raises(NotAManagerError):
        save(session, avi, "mine")
    with pytest.raises(NotAManagerError):
        drafts.week_drafts(session, avi, WEEK)
    with pytest.raises(NotAManagerError):
        drafts.preview(session, avi, WEEK, [draft.id])
    with pytest.raises(NotAManagerError):
        drafts.apply(session, avi, WEEK, draft.id, "0" * 64)
    with pytest.raises(NotAManagerError):
        drafts.remove(session, avi, WEEK, draft.id)
