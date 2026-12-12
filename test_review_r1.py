"""Regression cases for R1 evidence gates and author generation."""
import unittest

import cardinal
import persistence


STOCK = "setup { hold gm sand x1 hold gm salt x1 } "
MATERIAL = "material(sand), material(salt)"
WITNESSES = "witness(w), witness(x)"
GOLD = "source gold budget 1000000"


def amend(body, evidence=WITNESSES, witnesses=None, layer="L1"):
    source = f"amend p layer {layer} by gm origin ai with {evidence} {{ {body} }}"
    return cardinal.run(STOCK + source, witnesses=witnesses)


def registry(**fields):
    return {w: {"registrar": w, "about": ["p"], **fields} for w in ("w", "x")}


class AmendmentEvidence(unittest.TestCase):
    def assert_quarantined(self, world, reason):
        patch = world.patches["p"]
        self.assertEqual(patch.status, "quarantined")
        self.assertIn(reason, patch.reasons[0])
        self.assertEqual(world.patch_log[-1]["reasons"], patch.reasons)
        self.assertIsNone(world.gate)
        self.assertNotIn("gold", world.sources)

    def test_material_cannot_amend_world_law(self):
        for body in ("gate threshold 1", GOLD):
            with self.subTest(body=body):
                self.assert_quarantined(amend(body, MATERIAL), "count=0 < threshold=2")

    def test_id_only_witnesses_cannot_amend_world_law(self):
        witnesses = registry()
        for body in ("gate threshold 3", "gate threshold 1", GOLD):
            with self.subTest(body=body):
                self.assert_quarantined(amend(body, witnesses=witnesses), "count=0 < threshold=2")

    def test_witnesses_approve_canonical_body(self):
        witnesses = registry(expression="{ gate threshold 3 }")
        world = amend("gate // layout\n threshold 003", witnesses=witnesses)
        self.assertEqual(world.patches["p"].status, "promoted")
        self.assertEqual(world.patches["p"].evidence_ids, ("w", "x"))
        self.assertEqual(world.gate, 3)

    def test_substituted_body(self):
        witnesses = registry(expression="{ gate threshold 3 }")
        for body in ("gate threshold 1", GOLD):
            with self.subTest(body=body):
                self.assert_quarantined(amend(body, witnesses=witnesses), "expression-mismatch")

    def test_mixed_evidence_counts_only_eligible_sources(self):
        witnesses = registry()
        witnesses["w"]["expression"] = "{ gate threshold 3 }"
        evidence = MATERIAL + ", " + WITNESSES
        self.assert_quarantined(amend("gate threshold 3", evidence, witnesses), "count=1 < threshold=2")
        witnesses["x"]["expression"] = witnesses["w"]["expression"]
        self.assertEqual(amend("gate threshold 3", evidence, witnesses).gate, 3)

    def test_lower_layers_accept_material_and_optional_expression(self):
        for layer in ("L2", "L3"):
            for proof, fields in ((MATERIAL, {}), (WITNESSES, {}), (WITNESSES, {"expression": '{ log "ok" }'})):
                with self.subTest(layer=layer, proof=proof, fields=fields):
                    world = amend('log "ok"', proof, registry(**fields), layer)
                    self.assertEqual(world.patches["p"].status, "quarantined" if proof == MATERIAL else "promoted")


class AmendmentIsolation(unittest.TestCase):
    def test_new_return_type_must_fit_remaining_statements(self):
        source = ('func f(x:int):int=x '
                  f'amend p layer L1 by gm origin ai with {WITNESSES} '
                  '{ func f(x:int):str="bad" } ')
        witnesses = registry(expression='{ func f(x: int) : str = "bad" }')
        control = cardinal.run(source + 'propose f(1) by gm as q', witnesses=witnesses)
        self.assertEqual(control.patches["p"].status, "promoted")
        self.assertEqual(control.proposals["q"].value, "bad")
        world = cardinal.run(source + 'propose f(1)+1 by gm as q', witnesses=witnesses)
        patch = world.patches["p"]
        self.assertEqual(patch.status, "quarantined")
        self.assertIn("type-mismatch: + received str and int", patch.reasons[0])
        self.assertEqual(world.patch_log[-1]["reasons"], patch.reasons)
        self.assertEqual(world.proposals["q"].value, 2)

    def test_patch_tick_preserves_pending_event_and_clock(self):
        for layer in ("L1", "L2", "L3"):
            with self.subTest(layer=layer):
                proof = f" with {WITNESSES}" if layer == "L1" else ""
                world = cardinal.run(
                    'setup { hold gm ore x1 } on e { discard ore by gm } emit e '
                    f'amend p layer {layer} by gm origin ai{proof} {{ tick {{}} }} '
                    'propose count(gm,ore) by gm as observed',
                    witnesses=registry(expression="{ tick { } }"))
                self.assertEqual(world.patches["p"].status, "promoted")
                self.assertEqual(world.proposals["observed"].value, 1)
                self.assertEqual(world.tick_count, 0)
                self.assertEqual(world.inventory["gm", "ore"], 0)


class ProposalEvidence(unittest.TestCase):
    def test_unrelated_inventory(self):
        world = cardinal.run(STOCK + 'propose "king" by gm as q '
                             'promote q when evidence with material(salt), material(sand)')
        proposal = world.proposals["q"]
        self.assertEqual(proposal.status, "quarantined")
        self.assertEqual(proposal.reasons, ["below-threshold: count=0 < threshold=2"])
        self.assertNotIn("q", world.facts)

    def test_material_mentions_after_let_expansion(self):
        for expr, accepted in [('claim("ore exists")', False), ('count(gm, ore)', False),
                               ('claim("more exists")', False), ('"ore"', False)]:
            with self.subTest(expr=expr):
                world = cardinal.run('gate threshold 1 setup { hold gm mithril-ore x1 } '
                                     f'let stock = {expr} let alias = stock propose alias by gm as q '
                                     'promote q when evidence with material(mithril-ore)')
                self.assertEqual("q" in world.facts, accepted)


    def test_resume_retains_only_eligible_evidence(self):
        world = cardinal.run('gate threshold 1 ' + STOCK +
                             'propose claim("salt exists") by gm as q')
        restored = persistence.deserialize_world(persistence.serialize_world(world))
        cardinal.resume(restored, 'promote q when evidence with ' + MATERIAL)
        self.assertEqual(restored.proposals["q"].evidence, ("salt",))
        self.assertEqual(restored.inventory, {("gm", "salt"): 1, ("gm", "sand"): 1})


class GeneratedEvidence(unittest.TestCase):
    def test_agreement_uses_typed_values(self):
        for seed, output, accepted in [('1 + 2', '3', True), ('1', 'true', False),
                                       ('[true]', '[1]', False)]:
            with self.subTest(seed=seed, output=output):
                class Provider(cardinal.MockProvider):
                    def invent(self, seed, actor):
                        return output
                world = cardinal.run(f'author {{ invent {seed} by gm as q }} '
                                     f'promote q when evidence with {WITNESSES}',
                                     provider=Provider(), witnesses={
                                         w: {"registrar": w, "about": ["q"]} for w in ("w", "x")})
                self.assertEqual(world.facts, {"q": output} if accepted else {})

    def test_failed_generation_cannot_promote_or_revive(self):
        cases = [('', '"wheat" + " bread"', {}),
                 ('type point = Point(x: int, y: int)', 'Point(x: 2, y: 4)', {"claim": {"ctor": "Point"}})]
        for prefix, seed, binding in cases:
            for output in ['claim("poisoned bread")', '1 log "extra"', '1 + false']:
                with self.subTest(seed=seed, output=output):
                    class Provider(cardinal.MockProvider):
                        def invent(self, seed, actor):
                            return output
                    source = (f'{prefix} author {{ invent {seed} by tom as q }} '
                              f'promote q when evidence with {WITNESSES} '
                              f'revive q when evidence with {WITNESSES}')
                    world = cardinal.run(source, provider=Provider(), witnesses={
                        w: {"registrar": w, "about": ["q"], **binding} for w in ("w", "x")})
                    self.assertEqual(world.errors[0].code, "generation-failed:")
                    self.assertEqual(world.proposals["q"].status, "quarantined")
                    self.assertNotIn("q", world.facts)


class Continuation(unittest.TestCase):
    def test_resume_rejects_setup(self):
        setup = "setup { hold gm gold x1 }"
        world, log = persistence.run_with_replay("worth gold = 1 " + setup)
        for resume in (lambda: cardinal.resume(world, setup),
                       lambda: cardinal.resume(world, "import mine", modules={"mine": setup}),
                       lambda: persistence.resume_with_replay(world, log, setup)):
            with self.assertRaisesRegex(cardinal.TypeError, "setup-in-resume:"):
                resume()
            self.assertEqual(world.inventory, {("gm", "gold"): 1})
            self.assertEqual(len(log["segments"]), 1)

    def test_restored_guard_failure_matches_replay(self):
        segment = ('func f(n:int):bool = 1 / (n - 2) > [1][n] '
                   'rule r "" { r(m) :- stock(_,m,n), f(n) } '
                   'amend p layer L3 by gm origin ai { let x=listof r }')
        world, log = persistence.run_with_replay("setup { hold gm z x2 hold gm a x1 } " + segment.split("amend")[0])
        world = persistence.deserialize_world(persistence.serialize_world(world))
        persistence.resume_with_replay(world, log, segment)
        replay = persistence.replay_world(log)
        self.assertEqual(world.patches["p"].status, "quarantined")
        self.assertTrue(world.patches["p"].reasons)
        self.assertEqual(world.patches["p"].reasons, replay.patches["p"].reasons)
        self.assertEqual(persistence.world_hash(world), persistence.world_hash(replay))


class FinalReviewTests(unittest.TestCase):
    def test_integer_operand_cost(self):
        def steps(n):
            return cardinal.run(f"let x = {n} * {n}").usage["steps"]

        self.assertEqual(steps(2**64 - 1), 1)
        self.assertEqual(steps(2**64), 4)
        self.assertEqual(steps(2**128), 9)
        source = ["let a0 = 123456789"]
        source.extend(f"let a{i+1} = a{i} * a{i}" for i in range(20))
        with self.assertRaisesRegex(cardinal.LimitError, "limit-exceeded: steps"):
            cardinal.run("\n".join(source))

    def test_module_replay(self):
        modules = {"law": "module law gate threshold 1", "next": "module next"}
        source = 'import law\npropose "x" by gm as q'
        world, log = persistence.run_with_replay(source, modules=modules)
        self.assertEqual(persistence.world_hash(world),
                         persistence.world_hash(cardinal.run(source, modules=modules)))
        persistence.resume_with_replay(world, log, 'import next\npropose "y" by gm as r', modules=modules)
        replay = persistence.replay_world(log, modules=modules)
        self.assertEqual(persistence.world_hash(world), persistence.world_hash(replay))

    def test_decimal_literal_limit(self):
        with self.assertRaisesRegex(cardinal.ProgramError, "integer-literal-too-large:"):
            cardinal.run("let x = " + "9" * 4500)
        world = cardinal.run("propose " + "9" * 100 + " by gm as q")
        self.assertEqual(world.proposals["q"].value, 10**100 - 1)

    def test_surrogate_literals(self):
        for literal in ('"\ud800"', r'"\ud800"', r'"\udfff"'):
            with self.assertRaisesRegex(cardinal.ProgramError, "invalid-unicode:"):
                cardinal.run(f"propose {literal} by gm as q")
        world = cardinal.run(r'propose "\ud83d\ude00" by gm as q')
        self.assertEqual(world.proposals["q"].value, "😀")
        self.assertTrue(persistence.world_hash(world))

    def test_unknown_evidence_kind(self):
        events = {"evt": {"registrar": "evt", "about": ("p",), "expression": None}}
        error, seen = cardinal.verify("p", "gm", (("bogus", "evt"),), 1,
                                      cardinal.run(""), {}, events, {})
        self.assertEqual(error.code, "invalid-proof:")
        self.assertEqual(seen, ())
