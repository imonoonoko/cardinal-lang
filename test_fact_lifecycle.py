"""Public S4 transitions, declarations, provenance and persistence."""
import unittest
from pathlib import Path

import cardinal as c
import persistence as p
from livepatch import rollback_patch

SCENARIOS = Path(__file__).with_name("scenarios")
LAW, FIRST, SECOND, UP, OTHER = (SCENARIOS / "opposed_claims.cardl").read_text().splitlines()
DOWN = 'retract c1 when evidence >= 2 with witness(e), witness(g)'
REVIVE = 'revive c1 when evidence >= 2 with witness(f), witness(h)'
W = {w: {"direction": "refutes" if w in "eg" else "supports", "registrar": w, "about": ("c2" if w in "cd" else "c1",)} for w in "abcdefgh"}
CTX = {"witnesses": W}


def run(*lines, **inputs):
    return c.run("\n".join(lines), **(CTX | inputs))


class LifecycleTests(unittest.TestCase):
    def test_opposition(self):
        for asc, desc, winner, loser in ((UP, OTHER, "c1", "c2"), (OTHER, UP, "c2", "c1")):
            world = run("import laws", FIRST, SECOND, asc, desc, modules={"laws": LAW})
            self.assertEqual(set(world.facts), {winner})
            self.assertEqual(world.proposals[loser].status, "quarantined")
            self.assertEqual([e.code for e in world.errors], ["contradiction:"])
        self.assertEqual(set(run(FIRST, SECOND, UP, OTHER).facts), {"c1", "c2"})

    def test_declaration_errors(self):
        for source, error in [('opposes (1), 1', 'invalid-opposition:'),
                              ('opposes 1, 2\nopposes 2, 1', 'repeated-declaration:'),
                              ('tick { opposes 1, 2 }', 'only allowed at top level')]:
            with self.assertRaisesRegex(c.TypeError, error):
                run(source)

    def test_retract_gate(self):
        for stmt, code in [(DOWN.replace('witness(e)', 'witness(c)'), 'unbound-evidence:'),
                           (DOWN.replace('witness(e)', 'witness(pip)'), 'self-evidence:'),
                           (DOWN.replace(', witness(g)', ''), 'below-threshold:')]:
            world = run(FIRST, UP, stmt, witnesses=W | {"pip": W["a"]})
            self.assertEqual(world.log[-1]["error"].code, code)
            self.assertEqual(world.proposals["c1"].status, "promoted")
            self.assertEqual(set(world.facts), {"c1"})
        self.assertEqual(run(FIRST, DOWN).errors[-1].code, "invalid-state:")
        with self.assertRaises(c.ProgramError):
            run(DOWN)

    def test_history_and_revive(self):
        for old in "abe":
            world = run(FIRST, UP, DOWN, REVIVE.replace('(f)', f'({old})'), REVIVE)
            self.assertEqual([e.code for e in world.errors], ["duplicate-evidence:"])
            self.assertEqual(set(world.facts), {"c1"})
            self.assertEqual(world.fact_provenance["c1"]["retractions"], [
                {"line": 3, "evidence": ["e", "g"], "prior_evidence": ["a", "b"]}])
        world = run(LAW, FIRST, SECOND, UP, DOWN, OTHER, REVIVE)
        self.assertEqual(set(world.facts), {"c2"})
        self.assertEqual(world.proposals["c1"].status, "quarantined")
        self.assertEqual(world.errors[-1].code, "contradiction:")

    def test_persistence(self):
        source = "\n".join((LAW, FIRST, SECOND, UP, DOWN, OTHER))
        world, log = p.run_with_replay(source, **CTX)
        for restored in (p.deserialize_world(p.serialize_world(world)), p.replay_world(log)):
            self.assertEqual(p.world_hash(restored), p.world_hash(world))
            self.assertEqual(restored.proposals["c1"].status, "retracted")
            self.assertEqual(set(restored.facts), {"c2"})
        c.resume(world, REVIVE, **CTX)
        self.assertEqual(set(world.facts), {"c2"})

    def test_amend_rollback(self):
        header = 'amend patch layer L2 by pip origin user {'
        world = run(FIRST, UP, header, DOWN, '}')
        self.assertEqual(world.proposals["c1"].status, "retracted")
        restored = rollback_patch(world, "patch")
        self.assertEqual(set(restored.facts), {"c1"})
        failed = run(FIRST, UP, header, DOWN, DOWN, '}')
        self.assertEqual(failed.patches["patch"].status, "quarantined")
        self.assertEqual(set(failed.facts), {"c1"})


if __name__ == "__main__":
    unittest.main()
