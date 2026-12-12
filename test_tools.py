"""N11 formatter and REPL acceptance checks."""
import copy
import unittest
from pathlib import Path

if __package__:
    from . import cardinal, formatter, repl
else:
    import cardinal
    import formatter
    import repl


ROOT = Path(__file__).resolve().parent
SCENARIOS = ROOT / "scenarios"
SOURCES = (*sorted(SCENARIOS.glob("*.cardl")), ROOT / "game_on_core.cardl")


def contexts(name):
    """Yield the source prefix and context used by the reference runners."""
    if name == "branch_quest":
        yield "", dict(witnesses={"milla": {"about": ["q1", "y1", "c1"], "registrar": "milla"}})
        yield "setup { hold tom wheat x1 }\n", dict(witnesses={"milla": {"about": ["q1", "y1", "c1"], "registrar": "milla"}})
    elif name in ("quest", "author_quest", "origin_chain", "procedures", "modules_split", "game_on_core"):
        yield "", dict(witnesses={"milla": {"about": ["q1", "y1", "c1"], "registrar": "milla"}}, events={"event42": {"about": ["q1", "y1", "c1"], "registrar": "event42"}})
    elif name in ("stray", "stray_pending"):
        yield "", dict(witnesses={"ren": {"about": ["q1", "y1", "c1"], "registrar": "ren"}}, events={"salvage-log": {"about": ["q1", "y1", "c1"], "registrar": "salvage-log"}})
    elif name == "repromote_quarantined":
        yield "", dict(witnesses={"sam": {"about": ["q1", "y1", "c1"], "registrar": "sam"}})
    else:
        yield "", {}


def snapshot(world):
    return (
        world.facts,
        {name: (p.status, p.value, p.evidence) for name, p in world.proposals.items()},
        world.inventory,
        [str(error) for error in world.errors],
        world.usage,
    )


def outcome(source, **context):
    try:
        world = cardinal.run(source, **context)
    except Exception as exc:
        return type(exc).__name__, str(exc)
    return snapshot(world)


class ToolTests(unittest.TestCase):
    def test_formatter_preserves_outcomes(self):
        for path in SOURCES:
            original = path.read_text()
            for prefix, context in contexts(path.stem):
                with self.subTest(scenario=path.stem, prefix=prefix):
                    source = prefix + original
                    formatted = formatter.format_source(source)
                    formatted_context = context.copy()
                    if path.stem == "modules_split":
                        law = (SCENARIOS / "village_law.cardl").read_text()
                        context["modules"] = {"village_law": law}
                        formatted_context["modules"] = {"village_law": formatter.format_source(law)}
                    self.assertEqual(outcome(source, **context), outcome(formatted, **formatted_context))

    def test_formatter_idempotence(self):
        for path in SOURCES:
            with self.subTest(scenario=path.stem):
                formatted = formatter.format_source(path.read_text())
                self.assertEqual(formatter.format_source(formatted), formatted)

    def test_formatter_spacing(self):
        source = (SCENARIOS / "goron.cardl").read_text()
        source += "promote blade when evidence>=2 with witness ( milla ) , log_ref ( # event42 )"
        self.assertEqual(
            formatter.format_source(source),
            "source mithril-ore budget 1\n"
            "worth mithril-ore = 1 worth mithril-blade = 1 recipe make-mithril-blade consumes mithril-ore x1 produces mithril-blade\n"
            "setup {\n"
            "    hold goron mithril-ore x1\n"
            "}\n"
            "forge make-mithril-blade by goron\n"
            "promote blade when evidence >= 2 with witness(milla), log_ref(#event42)\n",
        )
        self.assertEqual(
            formatter.format_source('version 1 . 9\nlet n= - 2 - - 3\nlog "a\\\"b" // comment'),
            'version 1.9\nlet n = -2 - -3\nlog "a\\\"b"\n',
        )

    def test_formatter_rejects_invalid_syntax(self):
        with self.assertRaises(cardinal.ProgramError):
            formatter.format_source("setup {")

    def test_repl_runs_scenarios_one_statement_at_a_time(self):
        for name in ("quest", "goron", "bindings", "procedures"):
            with self.subTest(scenario=name):
                source = (SCENARIOS / f"{name}.cardl").read_text()
                _, context = next(contexts(name))
                session = repl.ReplSession(**context)
                for fragment in repl.split_statements(source):
                    session.feed(fragment)
                self.assertEqual(snapshot(session.world), snapshot(cardinal.run(source, **context)))

    def test_repl_continues_and_recovers(self):
        session = repl.ReplSession(witnesses={"milla": {"registrar": "milla", "about": ("q",)}, "zoe": {"registrar": "zoe", "about": ("q",)}})
        self.assertIsNone(session.world)
        world = session.feed("propose 1 by tom as q")
        saved = copy.deepcopy(world)
        with self.assertRaises(cardinal.TypeError):
            session.feed('log "must not run"\npromote missing when evidence >= 2 with witness(milla), witness(zoe)')
        self.assertEqual(snapshot(session.world), snapshot(world))
        self.assertEqual(world, saved)
        self.assertEqual(snapshot(session.feed(" \n")), snapshot(world))
        self.assertEqual(world, saved)
        promoted = session.feed("promote q when evidence >= 2 with witness(milla), witness(zoe)")
        expected = cardinal.run(
            "propose 1 by tom as q\npromote q when evidence >= 2 with witness(milla), witness(zoe)",
            witnesses={"milla": {"registrar": "milla", "about": ("q",)}, "zoe": {"registrar": "zoe", "about": ("q",)}},
        )
        self.assertEqual(snapshot(promoted), snapshot(expected))
        self.assertEqual(session.world.facts, {"q": "1"})

    def test_split_statements(self):
        source = (SCENARIOS / "goron.cardl").read_text()
        fragments = repl.split_statements(source)
        self.assertEqual(len(fragments), 6)
        self.assertEqual(fragments[4], "setup {\n    hold goron mithril-ore x1\n}")
        self.assertEqual(outcome(source), outcome("\n".join(fragments)))


if __name__ == "__main__":
    unittest.main()
