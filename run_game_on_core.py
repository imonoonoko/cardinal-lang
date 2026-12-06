"""Run the three example scenarios and the combined mini-game."""
from pathlib import Path
from mod_runtime import run_on_core

ROOT = Path(__file__).resolve().parent


def check(path):
    game = path.name == "game_on_core.cardl"
    source = path.read_text()
    result = run_on_core(source,
                         witnesses={"milla": {"about": ("q1",)},
                                    "tom": {"about": ("recovery",)}},
                         events={"event42": {"about": ("q1", "recovery")}})
    if game or path.stem == "pip":
        entries = result["quarantined"]
        assert len(entries) == 1 and entries[0]["reasons"], result
        assert entries[0]["proposal"]["speaker"] == "pip", result
        assert "missing-evidence:" in str(entries[0]["reasons"]), result
    if game or path.stem == "goron":
        assert result["inventory"]["goron"]["mithril-ore"] == 0, result
        assert "mithril-blade" in result["registered"], result
    if game or path.stem == "quest":
        pid, = [line.split()[-1] for line in source.splitlines()
                if line.strip().startswith("propose quest(")]
        assert pid in result["registered"], result


def main():
    failed = False
    for filename in ("scenarios/pip.cardl", "scenarios/goron.cardl",
                     "scenarios/quest.cardl", "game_on_core.cardl"):
        try:
            check(ROOT / filename)
        except Exception as error:
            print(f"FAIL {filename}: {error!r}")
            failed = True
        else:
            print(f"PASS {filename}")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
