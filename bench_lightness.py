"""Time complete Cardinal runs with the repetition counts from BRIEF_U7 §1."""
from pathlib import Path
from statistics import median
import subprocess
import sys
from time import perf_counter_ns
from unittest.mock import patch

import run_scenarios
from cardinal import run


ROOT = Path(__file__).resolve().parent


def measure(name, repetitions, operation, usage=None):
    times = []
    for _ in range(repetitions):
        start = perf_counter_ns()
        result = operation()
        times.append((perf_counter_ns() - start) / 1_000_000)
        if usage is None:
            usage = result.usage
        elif hasattr(result, "usage") and result.usage != usage:
            raise RuntimeError(f"non-deterministic usage for {name}")
    print(f"{name:32} {repetitions:4} {median(times):10.3f} "
          f"{usage['steps']:6} {usage['author']:6} {usage['evidence']:8}")


def main():
    print(f"{'scenario':32} reps  median ms  steps author evidence")
    for name in ("derived_rules", "parallel_determinism", "collections", "datatypes", "expressions"):
        source = (ROOT / "scenarios" / f"{name}.cardl").read_text()
        options = {}
        if name == "datatypes":
            claim = {"ctor": "Deliver", "fields": {"item": "wheat"}}
            options["witnesses"] = {w: {"about": ["quest"], "claim": claim} for w in ("milla", "zoe")}
        elif name == "expressions":
            options.update(witnesses={"milla": {"about": ("n1",)}},
                           events={"event42": {"about": ("n1",)}})
        measure(name, 15, lambda: run(source, **options))
        if name == "parallel_determinism":
            measure(name + " (4 workers)", 15, lambda: run(source, parallel=True, workers=4))

    # Collect usage outside the subprocess timing, including paired-world checks.
    totals = dict(steps=0, author=0, evidence=0)

    def counted(*args, **kwargs):
        world = run(*args, **kwargs)
        for key in totals:
            totals[key] += world.usage[key]
        return world

    with patch.object(run_scenarios, "run", counted):
        for name in run_scenarios.SCENARIOS:
            if not run_scenarios.check(name):
                raise RuntimeError(f"scenario failed: {name}")
    measure("run_scenarios overall", 7, lambda: subprocess.run(
        [sys.executable, str(ROOT / "run_scenarios.py")], stdout=subprocess.DEVNULL, check=True), totals)


if __name__ == "__main__":
    main()
