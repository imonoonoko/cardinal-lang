"""Borrowing, random draws, and provenance through the public execution APIs."""
import unittest

import cardinal
from livepatch import apply_live_patch, rollback_patch


class PrimitiveTests(unittest.TestCase):
    setup = ("worth ore = 1 worth bar = 1 worth wood = 1 worth coal = 1 recipe make-bar consumes ore produces bar "
             "recipe make-coal consumes wood produces coal "
             "recipe make-ore consumes wood produces ore "
             "setup { hold a ore x2 hold a wood x1 hold b ore x1 }\n")

    def test_nested_views_and_independent_forges(self):
        world = cardinal.run(self.setup + """view a ore as n in {
            view a ore as m in { tick { propose n + m by a as total } }
            propose n by a as remaining
        }
        forge make-bar by b
        forge make-coal by a""")
        self.assertEqual(world.proposals["total"].value, 4)
        self.assertEqual(world.proposals["remaining"].value, 2)
        self.assertEqual(world.inventory["a", "ore"], 2)
        self.assertEqual(world.inventory["b", "bar"], 1)
        self.assertEqual(world.inventory["a", "coal"], 1)

    def test_static_forge_restrictions(self):
        for body in (
            "tick { forge make-bar by a }",
            "forge make-ore by a",
            "forge make-bar by b",
            "forge make-coal by a",
        ):
            with self.subTest(body=body):
                with self.assertRaisesRegex(cardinal.TypeError, "borrow-violation: forge"):
                    cardinal.typecheck(self.setup + f"view a ore as n in {{ {body} }}")

    def test_escape(self):
        for expr, diagnostic in (
            ("n", "undeclared rule: n"),
            ("rng(n)", "borrow-escape: n"),
            ("origin of n", "proposal unavailable: n"),
        ):
            with self.subTest(expr=expr):
                with self.assertRaisesRegex(cardinal.TypeError, diagnostic):
                    cardinal.typecheck(f"view a ore as n in {{}} propose {expr} by a as p")

    def test_name_shadowing_and_reuse(self):
        world = cardinal.run(self.setup + """rule n "fallback"
        propose 9 by a as n
        view a ore as n in {
            view a wood as n in { propose n by a as inner }
            propose n by a as outer
        }
        propose n by a as fallback
        propose origin of n by a as proposal_origin""")
        self.assertEqual(world.proposals["inner"].value, 1)
        self.assertEqual(world.proposals["outer"].value, 2)
        self.assertEqual(world.proposals["fallback"].value, "n")
        self.assertEqual(world.proposals["proposal_origin"].value,
                         "proposed by a at line 3; status: proposed")
        generated = cardinal.run('view a ore as n in {} author { invent 3 by a as n }')
        self.assertTrue(generated.proposals["n"].generated)

    def test_rng_draws_and_replay(self):
        source = """propose rng(-2 + 1) by a as p
propose rng(2) by a as q
propose rng(-1) by a as r"""
        first = cardinal.run(source)
        replay = cardinal.run(source)
        self.assertEqual(first.proposals, replay.proposals)
        self.assertEqual(first.rng_log, replay.rng_log)
        self.assertEqual(first.rng_state, replay.rng_state)
        self.assertEqual(set(first.rng_state), {"-1", "2"})
        self.assertEqual([(d["seed"], d["draw"], d["line"]) for d in first.rng_log],
                         [(-1, 1, 1), (2, 1, 2), (-1, 2, 3)])
        values = [first.proposals[name].value for name in ("p", "q", "r")]
        self.assertEqual(values, [d["value"] for d in first.rng_log])
        self.assertEqual(len(set(values)), 3)
        for value in values:
            self.assertIs(type(value), int)
            self.assertGreaterEqual(value, 0)
            self.assertLess(value, 2**63)

    def test_condition_rng_leaves_draws_unchanged(self):
        first_draw = "propose rng(1) by a as first\n"
        control = cardinal.run(first_draw + "propose rng(1) by a as second")
        first_value = control.proposals["first"].value
        world = cardinal.run(first_draw + f"""if rng(1) == {first_value} and rng(2) >= 0 {{
            propose true by a as matched
        }}
        propose rng(1) by a as second""")
        self.assertTrue(world.proposals["matched"].value)
        self.assertEqual(world.proposals["second"].value, control.proposals["second"].value)
        self.assertEqual(world.rng_state, control.rng_state)
        self.assertEqual(world.rng_log, [
            control.rng_log[0], dict(control.rng_log[1], line=5),
        ])

    def test_bad_seed(self):
        for seed in ('"text"', "true"):
            with self.subTest(seed=seed):
                with self.assertRaisesRegex(cardinal.TypeError, "type-mismatch: rng seed must be int"):
                    cardinal.typecheck(f"propose rng({seed}) by a as p")

    def test_proposal_and_fact_origins(self):
        world = cardinal.run("""propose 1 by a as p
propose origin of p by a as before
promote p when evidence >= 2 with witness(z), witness(w)
author { invent origin of p by a as i }
quarantine i because "pending"
propose origin of i by a as pending
revive i when evidence >= 2 with witness(w), witness(z)
propose origin of i by a as after""", witnesses={"w": {"registrar": "w", "about": ("p", "i")}, "z": {"registrar": "z", "about": ("p", "i")}})
        self.assertEqual(world.proposals["before"].value, "proposed by a at line 1; status: proposed")
        self.assertEqual(world.proposals["i"].value, "proposed by a at line 1; status: promoted; evidence: w, z")
        self.assertEqual(world.proposals["pending"].value,
                         "generated by a via provider mock at line 4; status: quarantined")
        self.assertEqual(world.proposals["after"].value,
                         "generated by a via provider mock at line 4; status: promoted; evidence: w, z")
        self.assertEqual(world.facts, {"p": "1", "i": "origin of p"})
        self.assertEqual({k: {f: v for f, v in record.items() if f != "observations"}
                          for k, record in world.fact_provenance.items()}, {
            "p": dict(actor="a", line=1, origin="propose", generated=False, provider=None,
                      evidence=["w", "z"], expression="1"),
            "i": dict(actor="a", line=4, origin="author", generated=True, provider="mock",
                      evidence=["w", "z"], expression="origin of p"),
        })

    def test_unknown_origin(self):
        for name, source in (
            ("other", "propose origin of other by a as p"),
            ("later", "propose origin of later by a as p propose 1 by a as later"),
        ):
            with self.subTest(name=name):
                with self.assertRaisesRegex(cardinal.ProgramError, f"proposal unavailable: {name}"):
                    cardinal.run(source)

        source = "if false { propose 1 by a as skipped } propose origin of skipped by a as p"
        cardinal.typecheck(source)
        with self.assertRaisesRegex(cardinal.ProgramError, "proposal unavailable: skipped"):
            cardinal.run(source)

    def test_resource_origins(self):
        world = cardinal.run(self.setup + """forge make-ore by a
view a ore as n in { propose origin of n by a as forged }
view b ore as m in { propose origin of m by b as held }
view a absent as z in { propose origin of z by a as missing }""")
        self.assertEqual([p.value for p in world.proposals.values()], [
            "forged by a at line 2", "held by b (declared at line 1)", "unrecorded origin: a absent",
        ])
        self.assertEqual(world.resource_provenance["a", "ore"],
                         dict(source="forge", actor="a", line=2, consumes={"wood": 1},
                              lots=[dict(source="hold", line=1, quantity=2),
                                    dict(source="forge", actor="a", line=2, consumes={"wood": 1}, quantity=1)]))
        self.assertEqual(world.resource_provenance["b", "ore"], dict(source="hold", line=1, lots=[dict(source="hold", line=1, quantity=1)]))
        self.assertNotIn(("a", "absent"), world.resource_provenance)

    def test_live_count_across_amend(self):
        world = cardinal.run(self.setup + """view a ore as n in { propose n by a as before }
        amend add layer L2 by a origin user {
            forge make-ore by a
            view a ore as n in { propose n by a as inside }
        }
        view a ore as n in { propose n by a as after }""")
        self.assertEqual(world.patches["add"].status, "promoted")
        self.assertEqual([world.proposals[name].value for name in ("before", "inside", "after")],
                         [2, 3, 3])

    def test_amend_rejected_in_view(self):
        for body in ("", "tick { forge make-ore by a }"):
            with self.subTest(body=body):
                with self.assertRaisesRegex(cardinal.TypeError, "borrow-violation: amend"):
                    cardinal.typecheck(self.setup + f"""view a ore as n in {{
                        amend bad layer L3 by a origin user {{ {body} }}
                    }}""")

    def test_replay_and_rollback(self):
        source = "gate threshold 1 " + self.setup + "propose rng(2) by a as first"
        fragment = """amend add layer L2 by a origin user {
            forge make-coal by a
            view a ore as n in {
                propose rng(count(a, ore)) by a as p
                promote p when evidence >= 1 with witness(ore)
                propose origin of p by a as src
            }
        }"""
        first = apply_live_patch(source, fragment, witnesses={"ore": {"registrar": "smith", "about": ["p"]}})
        replay = apply_live_patch(source, fragment, witnesses={"ore": {"registrar": "smith", "about": ["p"]}})
        self.assertEqual(first.status, "promoted", first.reasons)
        self.assertEqual(replay.status, "promoted", replay.reasons)
        self.assertEqual(first.world, replay.world)
        self.assertEqual(first.world.inventory["a", "coal"], 1)
        self.assertIn("p", first.world.fact_provenance)
        self.assertEqual(first.world.proposals["src"].value,
                         "proposed by a at line 6; status: promoted; evidence: ore")
        draw = first.world.rng_log[-1]
        self.assertEqual((draw["seed"], draw["draw"]), (2, 2))

        restored = rollback_patch(first.world, "add")
        base = cardinal.run(source)
        for field in ("facts", "proposals", "inventory", "fact_provenance",
                      "resource_provenance", "rng_state", "rng_log"):
            with self.subTest(field=field):
                self.assertEqual(getattr(restored, field), getattr(base, field))
        self.assertEqual(restored.patches["add"].status, "rolled-back")
        cardinal.resume(restored, "propose rng(2) by a as retry")
        self.assertEqual(restored.proposals["retry"].value, draw["value"])
        self.assertEqual(restored.rng_log[-1]["draw"], 2)


if __name__ == "__main__":
    unittest.main()
