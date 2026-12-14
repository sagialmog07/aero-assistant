"""The answer key of `comparison/known.py` must be right before it can judge a solver."""

import csv
from datetime import timedelta
from pathlib import Path

import pytest

from app.scheduler.problem import Missing, Period, Person, Problem, Result, Slot
from comparison import known
from comparison.run import SOLVERS
from comparison.weeks import SIZES, SUNDAY, Size
from tests.scheduler_check import violations


def test_trying_all_finds_the_answer_of_a_week_solved_by_hand() -> None:
    # One operator and one technician, two shifts at the same time: only one can be staffed.
    period = Period(SUNDAY, SUNDAY + timedelta(hours=8))
    slots = tuple(
        Slot(n, n // 2, role, 1, 1, period, SUNDAY.date(), ("regular",))
        for n, role in enumerate(("operator", "technician") * 2)
    )
    people = (
        Person(
            id=0,
            is_operator=True,
            is_shift_manager=True,
            flies=frozenset({("operator", 1)}),
            license="regular",
            cap=5,
        ),
        Person(
            id=1,
            is_technician=True,
            is_technical_lead=True,
            flies=frozenset({("technician", 1)}),
            cap=5,
        ),
    )

    best = known.best_by_trying_all(Problem(slots, people, seed=1))

    assert best == known.Score(filled=2, complete_shifts=1, essentials=3)


@pytest.mark.parametrize("extra", [0, 4])
@pytest.mark.parametrize("size", known.FULL, ids=lambda size: size.name)
def test_the_planted_roster_is_legal_and_reaches_the_answer(size: Size, extra: int) -> None:
    for seed in range(20):
        week = known.planted(size, seed, extra)
        assert week.plant is not None
        empty = tuple(
            Missing(slot.id, "no_candidate")
            for slot in week.problem.slots
            if slot.id not in week.plant
        )

        assert len(empty) == extra
        assert violations(week.problem, Result(assignments=week.plant, missing=empty)) == []
        assert known.score(week.problem, week.plant) == week.answer
        # Nobody has a shift to spare, so no roster can fill more.
        assert sum(person.cap for person in week.problem.people) == week.answer.filled


@pytest.mark.parametrize("extra", [0, 1])
def test_both_ways_of_knowing_the_answer_agree(extra: int) -> None:
    small = Size("small", people=8, shifts=3, constraints=0.2, priorities=1)
    for seed in range(10):
        week = known.planted(small, seed, extra)

        assert known.best_by_trying_all(week.problem) == week.answer


def test_it_judges_every_solver_and_writes_the_csv(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(known, "KINDS", (known.KINDS[0], known.KINDS[2]))
    path = tmp_path / "known.csv"

    known.main(["--weeks", "2", "--csv", str(path)])

    with path.open(newline="", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    assert len(rows) == 2 * 2 * len(SOLVERS)
    assert {row["legal"] for row in rows} == {"True"}
    assert SIZES[0].name in capsys.readouterr().out
