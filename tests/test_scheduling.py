"""Running the scheduler against the database: what it reads, writes and refuses.

The algorithm's own rules are tested without a database in `test_scheduler_engine.py`.
"""

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.db import get_engine
from app.local_time import LOCAL_ZONE
from app.models import (
    Assignment,
    AuditEntry,
    Employee,
    PermissionRole,
    Platform,
    ScheduleRun,
    ShiftDemand,
)
from app.scheduler.problem import Result
from app.services import (
    assignments,
    calendar,
    constraints,
    scheduling,
    shifts,
    submissions,
)
from app.services.permissions import NotAManagerError
from tests.factories import make_employee

# The week of 10 January 2027, open to employees at the default "now" (28 December).
WEEK = datetime(2027, 1, 10).date()
MONDAY = datetime(2027, 1, 11, 8, 0, tzinfo=LOCAL_ZONE)


@pytest.fixture(autouse=True)
def clock(set_now: Callable[[datetime], None]) -> None:
    pass  # the default "now"


def add_person(session: Session, name: str, **fields: Any) -> Employee:
    values: dict[str, Any] = {
        "first_name": name,
        "work_email": f"{name}@example.com",
        "operator_2c": True,
    }
    person = make_employee(**(values | fields))
    session.add(person)
    session.flush()
    return person


@pytest.fixture
def boss(session: Session) -> Employee:
    return add_person(
        session,
        "boss",
        permission_role=PermissionRole.MANAGER,
        is_operator=False,
        operator_2c=False,
    )


def add_shift(
    session: Session,
    boss: Employee,
    start: datetime = MONDAY,
    hours: int = 8,
    operators: int = 1,
) -> ShiftDemand:
    """A 2c shift with only operators to fill (and one technician nobody here can be)."""
    return shifts.create_shift(
        session,
        boss,
        location="base",
        report_at=start,
        takeoff_at=start,
        landing_at=start + timedelta(hours=hours),
        end_at=start + timedelta(hours=hours),
        platform=Platform.P2C,
        operators=operators,
        technicians=1,
    )


def roster(session: Session) -> dict[tuple[int, str, int], int]:
    """(shift, role, position) -> employee."""
    return {
        (a.shift_demand_id, a.job_role.value, a.position): a.employee_id
        for a in session.scalars(select(Assignment))
    }


def lead(session: Session, name: str, **fields: Any) -> Employee:
    return add_person(session, name, is_shift_manager=True, **fields)


def test_a_run_fills_positions_and_records_itself(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana")
    noa = add_person(session, "noa")
    shift = add_shift(session, boss, operators=2)

    outcome = scheduling.run_week(session, boss, WEEK, seed=7)

    assert roster(session) == {
        (shift.id, "operator", 1): dana.id,
        (shift.id, "operator", 2): noa.id,
    }
    run = outcome.run
    assert (run.seed, run.filled_count, run.missing_count, run.timed_out) == (7, 2, 1, False)
    [missing] = run.missing
    assert (missing["job_role"], missing["position"], missing["reason"]) == (
        "technician",
        1,
        "no_candidate",
    )
    entry = session.scalars(select(AuditEntry).where(AuditEntry.action == "schedule_run")).one()
    assert entry.after == {"run_id": run.id, "seed": 7, "filled": 2, "missing": 1}


def test_a_seed_is_chosen_and_stored(session: Session, boss: Employee) -> None:
    run = scheduling.run_week(session, boss, WEEK).run

    assert 0 <= run.seed <= scheduling.MAX_SEED


def test_the_stored_seed_repeats_a_run(session: Session, boss: Employee) -> None:
    for number in range(6):
        lead(session, f"worker{number}")
    for day in range(3):
        add_shift(session, boss, MONDAY + timedelta(days=day))
    session.commit()
    first = scheduling.run_week(session, boss, WEEK)
    made = roster(session)
    seed = first.run.seed
    session.rollback()

    scheduling.run_week(session, boss, WEEK, seed=seed)

    assert roster(session) == made


def test_existing_assignments_are_kept_and_counted(session: Session, boss: Employee) -> None:
    # One shift is all dana asked for, and the manager already gave it.
    dana = lead(session, "dana", shifts_per_week=1)
    taken = add_shift(session, boss)
    empty = add_shift(session, boss, MONDAY + timedelta(days=2))
    assignments.assign(session, boss, taken.slots[0], dana)

    run = scheduling.run_week(session, boss, WEEK).run

    assert roster(session) == {(taken.id, "operator", 1): dana.id}
    by_shift = {(m["shift_id"], m["job_role"]): m["options"] for m in run.missing}
    assert by_shift[empty.id, "operator"] == [dana.id]  # offered, not assigned


def test_running_twice_changes_nothing_more(session: Session, boss: Employee) -> None:
    lead(session, "dana")
    add_shift(session, boss)
    scheduling.run_week(session, boss, WEEK)
    made = roster(session)

    second = scheduling.run_week(session, boss, WEEK).run

    assert roster(session) == made
    assert second.filled_count == 0


def test_the_workers_own_number_is_the_cap(session: Session, boss: Employee) -> None:
    # Two by contract, three requested: three are fine.
    dana = lead(session, "dana", shifts_per_week=2)
    submissions.set_desired_shifts(session, dana, dana.id, WEEK, 3)
    submissions.submit_week(session, dana, dana.id, WEEK)
    for day in range(4):
        add_shift(session, boss, MONDAY + timedelta(days=day))

    outcome = scheduling.run_week(session, boss, WEEK)

    assert len(roster(session)) == 3
    assert outcome.not_submitted == []


def test_a_worker_who_did_not_send_counts_as_available(session: Session, boss: Employee) -> None:
    # Entered a constraint but never pressed "send": it does not count.
    dana = lead(session, "dana")
    shift = add_shift(session, boss)
    constraints.add_constraint(
        session,
        dana,
        employee_id=dana.id,
        start_at=MONDAY,
        end_at=MONDAY + timedelta(hours=2),
        reason="x",
    )

    outcome = scheduling.run_week(session, boss, WEEK)

    assert roster(session) == {(shift.id, "operator", 1): dana.id}
    assert [person.id for person in outcome.not_submitted] == [dana.id]


@pytest.mark.parametrize("entered_by", ["manager", "owner who sent"])
def test_a_constraint_that_counts_blocks_the_shift(
    session: Session, boss: Employee, entered_by: str
) -> None:
    dana = lead(session, "dana")
    add_shift(session, boss)
    actor = boss if entered_by == "manager" else dana
    constraints.add_constraint(
        session,
        actor,
        employee_id=dana.id,
        start_at=MONDAY + timedelta(hours=7),
        end_at=MONDAY + timedelta(hours=9),
        reason="x",
    )
    if entered_by != "manager":
        submissions.submit_week(session, dana, dana.id, WEEK)

    scheduling.run_week(session, boss, WEEK)

    assert roster(session) == {}


def test_an_approved_absence_blocks_even_without_send(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana")
    add_shift(session, boss)
    calendar.add_absence(
        session,
        boss,
        employee_id=dana.id,
        start_at=MONDAY,
        end_at=MONDAY + timedelta(days=1),
        reason="x",
    )

    scheduling.run_week(session, boss, WEEK)

    assert roster(session) == {}


def test_a_deactivated_person_is_never_placed(session: Session, boss: Employee) -> None:
    lead(session, "dana", deactivated_at=MONDAY - timedelta(days=30), deactivated_by_id=boss.id)
    add_shift(session, boss)

    run = scheduling.run_week(session, boss, WEEK).run

    assert roster(session) == {}
    assert all(missing["options"] == [] for missing in run.missing)


def test_a_manager_with_a_job_role_may_be_placed(session: Session, boss: Employee) -> None:
    working = lead(session, "second", permission_role=PermissionRole.MANAGER)
    add_shift(session, boss)
    submissions.set_desired_shifts(session, working, working.id, WEEK, 1)  # volunteers

    scheduling.run_week(session, boss, WEEK)

    assert list(roster(session).values()) == [working.id]


def test_a_preferred_day_wins(session: Session, boss: Employee) -> None:
    lead(session, "dana")
    noa = lead(session, "noa")
    constraints.add_preference(session, boss, employee_id=noa.id, day=MONDAY.date())
    add_shift(session, boss)

    scheduling.run_week(session, boss, WEEK)

    assert list(roster(session).values()) == [noa.id]


def test_rest_is_kept_across_the_start_of_the_week(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana")
    # Saturday night of the week before, ending Sunday 06:00.
    saturday = datetime(2027, 1, 9, 22, 0, tzinfo=LOCAL_ZONE)
    before = add_shift(session, boss, saturday)
    assignments.assign(session, boss, before.slots[0], dana)
    add_shift(session, boss, datetime(2027, 1, 10, 12, 0, tzinfo=LOCAL_ZONE))

    scheduling.run_week(session, boss, WEEK)

    assert list(roster(session)) == [(before.id, "operator", 1)]


def test_a_constraint_in_the_next_week_blocks_a_night_shift(
    session: Session, boss: Employee
) -> None:
    dana = lead(session, "dana")
    # Saturday 22:00 to Sunday 06:00; the manager marked dana busy on Sunday morning.
    add_shift(session, boss, datetime(2027, 1, 16, 22, 0, tzinfo=LOCAL_ZONE))
    constraints.add_constraint(
        session,
        boss,
        employee_id=dana.id,
        start_at=datetime(2027, 1, 17, 4, 0, tzinfo=LOCAL_ZONE),
        end_at=datetime(2027, 1, 17, 9, 0, tzinfo=LOCAL_ZONE),
        reason="x",
    )

    scheduling.run_week(session, boss, WEEK)

    assert roster(session) == {}


def test_only_the_weeks_coming_shifts_are_filled(
    session: Session, boss: Employee, set_now: Callable[[datetime], None]
) -> None:
    lead(session, "dana")
    started = add_shift(session, boss, MONDAY)
    cancelled = add_shift(session, boss, MONDAY + timedelta(days=2))
    shifts.cancel_shift(session, boss, cancelled)
    coming = add_shift(session, boss, MONDAY + timedelta(days=4))
    add_shift(session, boss, MONDAY + timedelta(days=7))  # the next week
    set_now(MONDAY + timedelta(hours=1))

    run = scheduling.run_week(session, boss, WEEK).run

    assert list(roster(session)) == [(coming.id, "operator", 1)]
    assert {missing["shift_id"] for missing in run.missing} == {coming.id}
    assert started.id != coming.id


def test_a_run_needs_a_sunday_and_a_manager(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana")

    with pytest.raises(ValueError):
        scheduling.run_week(session, boss, MONDAY.date())
    with pytest.raises(NotAManagerError):
        scheduling.run_week(session, dana, WEEK)


# Concurrency


def test_two_runs_cannot_overlap(session: Session, boss: Employee) -> None:
    lead(session, "dana")
    add_shift(session, boss)
    session.commit()
    boss_id = boss.id
    scheduling.run_week(session, boss, WEEK)  # not committed: still running

    with Session(get_engine()) as second:
        manager = second.get_one(Employee, boss_id)
        with pytest.raises(scheduling.SchedulerBusyError):
            scheduling.run_week(second, manager, WEEK + timedelta(days=7))
        second.rollback()

        session.commit()  # the first run ends and releases the lock
        assert scheduling.run_week(second, manager, WEEK).run.filled_count == 0


def test_people_are_locked_until_the_run_is_saved(session: Session, boss: Employee) -> None:
    dana = lead(session, "dana")
    session.commit()
    dana_id = dana.id
    scheduling.run_week(session, boss, WEEK)

    # A manual assignment or a deactivation takes this lock, so it has to wait.
    with get_engine().connect() as other:
        found = other.execute(
            text("SELECT id FROM employee WHERE id = :id FOR NO KEY UPDATE SKIP LOCKED"),
            {"id": dana_id},
        )
        assert found.first() is None


def test_nothing_is_saved_if_the_database_refuses_a_row(
    session: Session, boss: Employee, monkeypatch: pytest.MonkeyPatch
) -> None:
    dana = lead(session, "dana")
    first = add_shift(session, boss)
    second = add_shift(session, boss)  # at the same time
    session.commit()
    both = {first.slots[0].id: dana.id, second.slots[0].id: dana.id}
    # As if the roster had changed under the run's feet.
    monkeypatch.setattr(scheduling, "solve", lambda problem: Result(assignments=both))

    with pytest.raises(scheduling.RosterChangedError):
        scheduling.run_week(session, boss, WEEK)
    session.commit()

    assert roster(session) == {}
    assert session.scalars(select(ScheduleRun)).all() == []


# Speed


def test_more_people_and_shifts_do_not_mean_more_queries(
    session: Session, boss: Employee, count_queries: Callable[[Callable[[], object]], int]
) -> None:
    boss_id = boss.id

    def run() -> None:
        scheduling.run_week(session, session.get_one(Employee, boss_id), WEEK, seed=1)
        session.rollback()

    def add(numbers: range) -> None:
        for number in numbers:
            lead(session, f"worker{number}")
            add_shift(session, boss, MONDAY + timedelta(minutes=number))
        session.commit()

    add(range(2))
    few = count_queries(run)
    add(range(2, 8))

    assert count_queries(run) == few
