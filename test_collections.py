"""Scalar lists across author-time checks, execution, and format-1 storage."""
import json
from pathlib import Path
import unittest

import cardinal as c
from formatter import format_source
from livepatch import rollback_patch
import persistence as p
from repl import ReplSession


SCENARIOS = Path(__file__).parent / "scenarios"


class CollectionTests(unittest.TestCase):
    def test_scenario_and_replay(self):
        source = (SCENARIOS / "collections.cardl").read_text()
        world, log = p.run_with_replay(source)
        self.assertEqual(world.proposals["numbers"].value, [1, 4, 9])
        for other in (c.run(source), p.replay_world(log),
                      p.deserialize_world(p.serialize_world(world))):
            self.assertEqual(world.log, other.log)
            self.assertEqual(p.world_hash(world), p.world_hash(other))

    def test_repl_and_format(self):
        session = ReplSession()
        session.feed('let xs = [] + ["ore"]')
        self.assertEqual(session.feed("propose xs[0] by a as q").proposals["q"].value, "ore")
        self.assertEqual(format_source("proc f(xs:list [ int ]){propose [ xs [ 0 ],2 ] by a as q}"),
                         "proc f(xs: list[int]) { propose [xs[0], 2] by a as q }\n")

    def test_bounds(self):
        for i in ("-1", "2"):
            with self.assertRaisesRegex(c.TypeError, "list-index:"):
                c.typecheck(f"let x = [0, 1][{i}]")
            source = f"let i = {i} let x = [0, 1][i]"
            c.typecheck(source)
            with self.assertRaisesRegex(c.ProgramError, "list-index:") as ex:
                c.run(source)
            self.assertNotIsInstance(ex.exception, c.TypeError)
        with self.assertRaisesRegex(c.TypeError, "list-index:"):
            c.typecheck("let x = [][0]")

    def test_invalid_lists(self):
        for expr in ("[[0]]", "[1, true]", "[true] == [1]", "[1] + 1",
                     'len("a" + "b")', '"a"[0]', "[1][false]", "[] < []"):
            with self.subTest(expr=expr), self.assertRaisesRegex(c.TypeError, "type-mismatch:"):
                c.typecheck("let x = " + expr)
        for source in ("let x = [1,]", "proc f(x: list[list[int]]) {}",
                       "let ps = witness(a)", "propose 1 by a as q promote q when evidence with [1]"):
            with self.assertRaises(c.ProgramError):
                c.typecheck(source)

    def test_values_and_condition_purity(self):
        world = c.run('''proc f(bs: list[bool], ss: list[str]) {
            if bs[0] and [] != ss and len([rng(4)]) == 1 {
                propose ss + [] by a as names
            }
        }
        call f([true], ["ore"])
        propose len("old") by a as legacy
        author { invent ["ore", "bar"] by a as generated }''', provider=c.MockProvider())
        self.assertEqual(world.proposals["legacy"].value, 'len("old")')
        self.assertEqual(world.proposals["names"].value, ["ore"])
        self.assertEqual(world.proposals["generated"].value, ["ore", "bar"])
        self.assertEqual(world.rng_log, [])

    def test_inventory_and_evidence(self):
        world = c.run('''worth ore = 1 worth bar = 1 recipe make consumes ore x2 produces bar
        setup { hold a ore x3 }
        let names = ["ore"]
        view a ore as held in { propose [held] by a as snapshot }
        let x = names[0]
        let y = names[0]
        propose [count(a, x), count(a, y)] by a as counts
        forge make by a
        promote counts when evidence >= 2 with material(ore)''')
        self.assertEqual(world.proposals["counts"].value, [3, 3])
        self.assertEqual(world.proposals["snapshot"].value, [3])
        self.assertEqual(world.inventory, {("a", "ore"): 1, ("a", "bar"): 1})
        self.assertEqual(world.errors[-1].code, "below-threshold:")

    def test_old_world_and_author_time_atomicity(self):
        world = c.run("propose 7 by a as old")
        doc = json.loads(p.serialize_world(world))
        self.assertEqual(doc["version"], 2)
        self.assertEqual(doc["world"]["proposals"]["old"]["value"], {"type": "int", "value": 7})
        del doc["world"]["tick_count"]  # Earlier format-1 worlds omit the ordinal.
        with self.assertRaises(ValueError):
            p.deserialize_world(json.dumps(doc))
        restored = p.deserialize_world(p.serialize_world(world))
        before = p.world_hash(world)
        self.assertEqual(p.world_hash(restored), before)
        with self.assertRaisesRegex(c.TypeError, "type-mismatch:"):
            c.resume(restored, 'propose 1 by a as new let bad = [1, "ore"]')
        self.assertEqual(p.world_hash(restored), before)

    def test_atom_schema_and_rollback(self):
        for literal, elem, values in (("[]", "never", []), ("[true]", "bool", [True]),
                                      ('["ore"]', "str", ["ore"]), ("[2]", "int", [2])):
            world = c.run((SCENARIOS / "patch_ok.cardl").read_text().split("amend")[0] + f"propose {literal} by tom as q")
            self.assertEqual(world.proposals["q"].expression, literal)
            c.resume(world, (SCENARIOS / "patch_ok.cardl").read_text())
            doc = json.loads(p.serialize_world(world))
            self.assertEqual(doc["version"], 2)
            atom = doc["world"]["proposals"]["q"]["value"]
            self.assertEqual(atom, {"type": "list", "elem": elem,
                                    "value": [{"type": elem, "value": v} for v in values]})
            restored = p.deserialize_world(json.dumps(doc))
            self.assertEqual(p.world_hash(rollback_patch(world, "p1")),
                             p.world_hash(rollback_patch(restored, "p1")))
            atom["elem"] = "bool" if elem != "bool" else "int"
            with self.assertRaises(ValueError):
                p.deserialize_world(json.dumps(doc))


if __name__ == "__main__":
    unittest.main()
