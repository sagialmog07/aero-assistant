"""Run both solvers on the same made-up weeks and print the comparison as a Markdown table.

uv run python -m comparison.run                 # 50 weeks of each size
uv run python -m comparison.run --weeks 5       # quicker
"""

import argparse
import platform
import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from importlib.metadata import version
from statistics import mean

from app.scheduler import greedy
from app.scheduler.problem import Problem, Result
from comparison import cpsat
from comparison.measures import Measures, measure
from comparison.weeks import SIZES, Size, week

SOLVERS: tuple[tuple[str, Callable[[Problem], Result]], ...] = (
    ("Greedy alone", partial(greedy.solve, repair=False)),
    ("Greedy and repair (the app)", greedy.solve),
    ("CP-SAT", cpsat.solve),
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


def table(size: Size, weeks: int, time_limit: float) -> str:
    problems = [week(size, seed, time_limit) for seed in range(weeks)]
    lines = [
        f"**{size.name}**: {size.people} people, {len(problems[0].slots)} positions, "
        f"{size.priorities} weekly priorities.",
        "",
        "| Solver | Missing positions | Missing drivers | Priorities met "
        "| Shifts short of contracts | Preferred days | Run time, mean (longest) "
        "| Cut off by the limit |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for name, solver in SOLVERS:
        runs = [run(problem, solver) for problem in problems]
        found = [r.measures for r in runs]
        lines.append(
            f"| {name} "
            f"| {mean(m.missing for m in found):.2f} "
            f"| {mean(m.missing_drivers for m in found):.2f} "
            f"| {mean(m.priorities_met for m in found):.2f} "
            f"| {mean(m.short_of_contracts for m in found):.2f} "
            f"| {mean(m.preferred_days for m in found):.2f} "
            f"| {_time(mean(r.seconds for r in runs))} ({_time(max(r.seconds for r in runs))}) "
            f"| {sum(r.timed_out for r in runs)} of {weeks} |"
        )
    return "\n".join(lines)


def _time(seconds: float) -> str:
    return f"{seconds:.1f} s" if seconds >= 1 else f"{seconds * 1000:.1f} ms"


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--weeks", type=int, default=50, help="weeks of each size")
    parser.add_argument("--time-limit", type=float, default=10.0, help="seconds for one week")
    options = parser.parse_args(arguments)
    print(
        f"Averages per week over {options.weeks} made-up weeks of each size; "
        f"limit {options.time_limit:g} s a week; CP-SAT {version('ortools')} with "
        f"{cpsat.WORKERS} workers; {platform.system()} {platform.machine()}.\n"
    )
    for size in SIZES:
        print(table(size, options.weeks, options.time_limit), end="\n\n", flush=True)


if __name__ == "__main__":
    main()
