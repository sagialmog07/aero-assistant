"""Run both solvers on the same made-up weeks and print the comparison as a Markdown table.

uv run python -m comparison.run                 # 50 weeks of each size
uv run python -m comparison.run --weeks 5       # quicker
uv run python -m comparison.run --csv out.csv   # also one row per week and solver

With --csv, the tables on stdout stay the same and a short summary of greedy against
CP-SAT is printed to stderr.
"""

import argparse
import csv
import platform
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from importlib.metadata import version
from pathlib import Path
from statistics import mean

from app.scheduler import exact, greedy
from app.scheduler.problem import Problem, Result
from comparison.measures import Measures, measure
from comparison.weeks import SIZES, Size, week

EXACT = "CP-SAT (the app)"
SOLVERS: tuple[tuple[str, Callable[[Problem], Result]], ...] = (
    ("Greedy alone", partial(greedy.solve, repair=False)),
    ("Greedy and repair", greedy.solve),
    (EXACT, exact.solve),
)
CSV_COLUMNS = (
    "size",
    "seed",
    "solver",
    "missing",
    "missing_drivers",
    "priorities_met",
    "short_of_contracts",
    "preferred_days",
    "seconds",
    "timed_out",
    "status",
)


@dataclass(frozen=True)
class Run:
    measures: Measures
    seconds: float
    timed_out: bool


def run(problem: Problem, solver: Callable[[Problem], Result]) -> Run:
    started = time.perf_counter()
    result = solver(problem)
    seconds = time.perf_counter() - started
    return Run(measure(problem, result), seconds, result.timed_out)


# Each solver's runs, one for each week, in the order of the seeds.
Runs = dict[str, list[Run]]


def solve_all(problems: list[Problem]) -> Runs:
    return {name: [run(problem, solver) for problem in problems] for name, solver in SOLVERS}


def table(size: Size, problems: list[Problem], solved: Runs) -> str:
    lines = [
        f"**{size.name}**: {size.people} people, {len(problems[0].slots)} positions, "
        f"{size.priorities} weekly priorities.",
        "",
        "| Solver | Missing positions | Missing drivers | Priorities met "
        "| Shifts short of contracts | Preferred days | Run time, mean (longest) "
        "| Cut off by the limit |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for name, runs in solved.items():
        found = [r.measures for r in runs]
        lines.append(
            f"| {name} "
            f"| {mean(m.missing for m in found):.2f} "
            f"| {mean(m.missing_drivers for m in found):.2f} "
            f"| {mean(m.priorities_met for m in found):.2f} "
            f"| {mean(m.short_of_contracts for m in found):.2f} "
            f"| {mean(m.preferred_days for m in found):.2f} "
            f"| {_time(mean(r.seconds for r in runs))} ({_time(max(r.seconds for r in runs))}) "
            f"| {sum(r.timed_out for r in runs)} of {len(problems)} |"
        )
    return "\n".join(lines)


def csv_rows(size: Size, solved: Runs) -> list[tuple[object, ...]]:
    """One row for each week and solver, in the order of `CSV_COLUMNS`."""
    return [
        (
            size.name,
            seed,
            name,
            r.measures.missing,
            r.measures.missing_drivers,
            r.measures.priorities_met,
            r.measures.short_of_contracts,
            r.measures.preferred_days,
            f"{r.seconds:.6f}",
            r.timed_out,
            _status(r) if name == EXACT else "",
        )
        for seed, week_runs in enumerate(zip(*solved.values(), strict=True))
        for name, r in zip(solved, week_runs, strict=True)
    ]


def _status(found: Run) -> str:
    """OPTIMAL means the stages the app proves (positions, complete shifts, essentials) all
    ended OPTIMAL. The later wish stages have a fixed amount of work and are not counted.
    """
    return "FEASIBLE" if found.timed_out else "OPTIMAL"


def summary(size: Size, solved: Runs) -> str:
    """How often CP-SAT proved its answer, and how far each greedy was behind it."""
    exact_runs = solved[EXACT]
    proved = sum(_status(r) == "OPTIMAL" for r in exact_runs) / len(exact_runs)
    lines = [f"{size.name}: CP-SAT proved OPTIMAL in {proved:.1%} of weeks."]
    for name, runs in solved.items():
        if name == EXACT:
            continue
        extra = [
            g.measures.missing - e.measures.missing for g, e in zip(runs, exact_runs, strict=True)
        ]
        lines.append(
            f"  {name}: matched CP-SAT on missing positions in "
            f"{extra.count(0) / len(extra):.1%} of weeks; extra missing positions: "
            f"mean {mean(extra):.2f}, worst {max(extra)}."
        )
    return "\n".join(lines)


def _time(seconds: float) -> str:
    return f"{seconds:.1f} s" if seconds >= 1 else f"{seconds * 1000:.1f} ms"


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--weeks", type=int, default=50, help="weeks of each size")
    parser.add_argument("--time-limit", type=float, default=10.0, help="seconds for one week")
    parser.add_argument("--csv", type=Path, help="write one row per week and solver here")
    options = parser.parse_args(arguments)
    # Opened before the runs, so that a path that cannot be written fails at once.
    out = None
    if options.csv:
        options.csv.parent.mkdir(parents=True, exist_ok=True)
        out = options.csv.open("w", newline="", encoding="utf-8")
    print(
        f"Averages per week over {options.weeks} made-up weeks of each size; "
        f"limit {options.time_limit:g} s a week; CP-SAT {version('ortools')} with "
        f"{exact.WORKERS} worker; {platform.system()} {platform.machine()}.\n"
    )
    rows: list[tuple[object, ...]] = []
    summaries = []
    for size in SIZES:
        problems = [week(size, seed, options.time_limit) for seed in range(options.weeks)]
        solved = solve_all(problems)
        print(table(size, problems, solved), end="\n\n", flush=True)
        rows += csv_rows(size, solved)
        summaries.append(summary(size, solved))
    if out:
        with out:
            writer = csv.writer(out)
            writer.writerow(CSV_COLUMNS)
            writer.writerows(rows)
        print("\n".join(summaries), file=sys.stderr)


if __name__ == "__main__":
    main()
