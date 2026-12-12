import unittest

import cardinal
from livepatch import apply_live_patch


class ConditionalTests(unittest.TestCase):
    def test_count_selects_branch(self):
        source = '''if count(a, ore) > 0 {
            log "stocked"
        } else {
            log "empty"
        }'''
        for setup, branch, message in (
            ("setup { hold a ore x1 }\n", "then", "stocked"),
            ("", "else", "empty"),
        ):
            with self.subTest(branch=branch):
                decision, action = cardinal.run(setup + source).log[-2:]
                self.assertEqual(decision["statement"], source)
                self.assertEqual(decision["condition"], "(count(a, ore) > 0)")
                self.assertEqual(decision["branch"], branch)
                self.assertEqual(action["message"], message)

    def test_proposal_status_in_condition_and_general_expression(self):
        world = cardinal.run('''
            author { invent true by a as p }
            propose status of p by a as initial
            promote p when evidence >= 2 with witness(b), witness(zoe)
            propose true by a as q
            quarantine q because "unverified"
            if status of p == "promoted" { log "ready" }
            if status of q == "promoted" { log "ready" }
            else if status of q == "quarantined" { log "isolated" }
        ''', witnesses={"b": {"registrar": "b", "about": ("p",)}, "zoe": {"registrar": "zoe", "about": ("p",)}})
        self.assertEqual(world.proposals["initial"].value, "proposed")
        self.assertEqual([e["message"] for e in world.log if "message" in e], ["ready", "isolated"])

    def test_else_if_ast_and_nested_execution(self):
        source = 'if false {} else if true { if true { log "inner" } } else { log "outer" }'
        outer, = cardinal.Parser(source).parse()
        nested, = outer.args[2]
        self.assertEqual(outer.raw, source)
        self.assertEqual(nested.kind, "if")
        self.assertEqual(nested.raw, source.removeprefix("if false {} else "))
        inner, = nested.args[1]
        self.assertEqual(inner.args[2], ())
        world = cardinal.run(source)
        self.assertEqual([e["branch"] for e in world.log if "branch" in e], ["else", "then", "then"])
        self.assertEqual(world.log[-1]["message"], "inner")

    def test_rng_is_pure_and_world_is_deterministic(self):
        source = '''
            gate threshold 1 worth ore = 1 worth bar = 1 recipe make-bar consumes ore produces bar
            setup { hold a ore x1 }
            propose rng(7) by a as first
            if rng(rng(7)) == rng(rng(7)) {
                forge make-bar by a
                propose quest("deliver bar") by a as q
                promote q when evidence >= 1 with material(bar)
            }
            propose rng(7) by a as second
        '''
        world = cardinal.run(source)
        self.assertEqual(world, cardinal.run(source))
        self.assertEqual(world.inventory["a", "bar"], 1)
        self.assertEqual(world.facts, {})
        self.assertEqual([(e["seed"], e["draw"]) for e in world.rng_log], [(7, 1), (7, 2)])

    def test_condition_type_errors(self):
        for condition, error in (
            ("1", "non-bool-condition:"),
            ('claim("x")', "condition-claim:"),
            ('true or rng(claim("x")) > 0', "condition-claim:"),
            ("r", "condition-rule:"),
            ("rng(r) > 0", "condition-rule:"),
            ('status of missing == "promoted"', "unknown-proposal:"),
        ):
            with self.subTest(condition=condition), self.assertRaisesRegex(cardinal.TypeError, f"line 2: {error}"):
                cardinal.typecheck(f'rule r "rule"\nif {condition} {{}}')

    def test_unchosen_branch_has_no_effects(self):
        world = cardinal.run('''
            gate threshold 1 worth ore = 1 worth bar = 1 recipe make-bar consumes ore produces bar
            setup { hold a ore x1 }
            if true { propose count(a, ore) > 0 by a as chosen } else {
                propose rng(7) by a as skipped
                forge make-bar by a
            }
            promote chosen when evidence >= 1 with material(ore)
        ''')
        self.assertEqual(set(world.proposals), {"chosen"})
        self.assertEqual(world.proposals["chosen"].status, "quarantined")
        self.assertNotIn(("a", "bar"), world.inventory)
        self.assertEqual(world.inventory["a", "ore"], 1)
        self.assertEqual(len(world.log), 4)
        self.assertEqual(world.rng_log, [])

    def test_branches_use_independent_state(self):
        source = '''
            worth ore = 1 worth bar = 1 recipe make-bar consumes ore produces bar
            setup { hold a ore x1 }
            worth blade = 1 recipe make-blade consumes bar produces blade
            if true {
                forge make-bar by a
                propose true by a as p
            } else {
                forge make-bar by a
                propose false by a as p
            }
            forge make-blade by a
        '''
        self.assertEqual(cardinal.run(source).inventory["a", "blade"], 1)
        for source in (
            source.replace('forge make-bar by a\n                propose false', 'propose false'),
            'worth ore = 1 worth bar = 1 recipe make-bar consumes ore produces bar if false { forge make-bar by a }',
        ):
            with self.assertRaisesRegex(cardinal.TypeError, "unbacked-forge:"):
                cardinal.typecheck(source)
        with self.assertRaisesRegex(cardinal.ProgramError, "proposal unavailable: p"):
            cardinal.run('if false { propose true by a as p } propose status of p by a as q')

    def test_tick_view_and_amend(self):
        source = '''
            worth ore = 1 worth bar = 1 recipe make-bar consumes ore produces bar
            setup { hold a ore x1 }
            worth scrap = 1 recipe make-scrap consumes ore produces scrap
            tick { view a ore as n in {
                if n == 1 and origin of n != "" { log "borrowed" }
            } }
        '''
        patch = '''amend p layer L2 by a origin user {
            if false { forge make-scrap by a }
            else { forge make-bar by a }
        }'''
        world = cardinal.run(source + patch)
        self.assertEqual(world.patches["p"].status, "promoted")
        self.assertEqual(world.log[2]["message"], "borrowed")
        self.assertEqual(world.inventory["a", "bar"], 1)
        self.assertNotIn(("a", "scrap"), world.inventory)
        live = apply_live_patch(source, patch)
        self.assertEqual(live.status, "promoted", live.reasons)

    def test_context_restrictions_apply_in_both_branches(self):
        for source, error in (
            ("setup { if true {} }", "setup accepts only hold"),
            ("author { if true {} }", "author block allows only author effects"),
            ("tick { if false { author {} } }", "author-effect-in-runtime:"),
            ("amend p layer L2 by a origin user { if true {} else if false { author {} } }",
             "author-effect-in-runtime:"),
            ("worth ore = 1 worth bar = 1 recipe make-bar consumes ore produces bar view a ore as n in { if false { forge make-bar by a } }",
             "borrow-violation:"),
            ("if true { view a ore as n in {} } if n > 0 {}", "condition-rule:"),
            ('view a ore as n in { if status of n == "promoted" {} }', "unknown-proposal:"),
        ):
            with self.subTest(source=source), self.assertRaisesRegex(cardinal.TypeError, error):
                cardinal.typecheck(source)


if __name__ == "__main__":
    unittest.main()
