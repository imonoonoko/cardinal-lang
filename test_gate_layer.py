"""S3 gate floors, patch effects and atomic publication."""
import unittest

import cardinal as c
import persistence
from livepatch import apply_live_patch, rollback_patch


CLAIM = "propose 1 by tom as q "
ONE = "promote q when evidence >= 1 with witness(w)"
PROOFS = {w: {"registrar": w, "about": ("q", "p")} for w in ("w", "x", "y")}
STOCK = """worth ore = 1 worth bar = 1 recipe smelt consumes ore produces bar
source ore budget 2
setup { hold tom ore x1 }
proc smith() { forge smelt by tom }
proc work() { call smith() }
"""


def patch(layer, body, proofs=""):
    return f"amend p layer {layer} by tom origin user {proofs} {{ {body} }}"


def patch_proofs(body):
    return {w: {"registrar": w, "about": ["p"], "expression": "{ " + body + " }"} for w in PROOFS}


class GateLayerTests(unittest.TestCase):
    def test_default_explicit_and_omitted(self):
        world = c.run(CLAIM + ONE, witnesses=PROOFS)
        self.assertEqual(world.proposals["q"].status, "quarantined")
        self.assertEqual(world.errors[0].detail, "count=1 < threshold=2")
        for action in (ONE, ONE.replace(" >= 1", "")):
            world = c.run("import law " + CLAIM + action, witnesses=PROOFS,
                          modules={"law": "module law gate threshold 1"})
            self.assertIn("q", world.facts)
            self.assertEqual(world.log[-1]["threshold"], 1)

    def test_static_and_dynamic_all_transitions(self):
        for verb in ("promote", "revive", "retract"):
            action = ONE.replace("promote", verb)
            if verb == "retract":
                action = action.replace("witness(w)", "witness(y)")
            with self.subTest(verb=verb), self.assertRaisesRegex(c.TypeError, "threshold-below-gate:"):
                c.typecheck("gate threshold 2 " + CLAIM + action)
            prefix = {"promote": "", "revive": 'quarantine q because "pending" ',
                      "retract": "promote q when evidence with witness(w), witness(x) "}[verb]
            source = "gate threshold 2 " + CLAIM + prefix + action.replace(">= 1", ">= 2 - 1")
            world = c.run(source, witnesses=PROOFS)
            self.assertEqual(world.errors[-1].code, "below-threshold:")
            self.assertEqual(world.log[-1]["threshold"], 2)
            missing = c.run(source.replace("2 - 1 with witness(w)", "2 - 1 with witness(z)"), witnesses=PROOFS)
            self.assertIn("threshold=2", missing.errors[-1].detail)

    def test_invalid_gate(self):
        for decl in ("gate threshold 0", "gate threshold -1", "gate threshold 2 - 1",
                     "gate threshold 1 gate threshold 2", "tick { gate threshold 1 }"):
            with self.subTest(decl=decl), self.assertRaises(c.TypeError):
                c.typecheck(decl)

    def test_layer_precedes_body(self):
        base = c.run(STOCK + CLAIM)
        for body in ("forge smelt by tom", "draw ore from source by tom", "call work()",
                     "promote q when evidence with witness(w), witness(x)"):
            body = "propose rng(7) by tom as extra " + body
            for layer, status in (("L3", "quarantined"), ("L2", "promoted")):
                world = c.run(STOCK + CLAIM + patch(layer, body), witnesses=PROOFS)
                self.assertEqual(world.patches["p"].status, status, world.patches["p"].reasons)
                if layer == "L3":
                    self.assertEqual(world.errors[-1].code, "insufficient-layer:")
                    for attr in ("inventory", "facts", "proposals", "rng_state", "rng_log", "sources"):
                        self.assertEqual(getattr(world, attr), getattr(base, attr))
                else:
                    self.assertIn("extra", world.proposals)
                    self.assertEqual(len(world.rng_log), 1)

    def test_each_effect_and_nested_calls(self):
        for body in ("forge smelt by tom", "draw ore from source by tom",
                     "promote q when evidence with witness(w), witness(x)",
                     "tick { view tom ore as n in { if false { call work() } } }",
                     "let r = rng(1)"):
            result = apply_live_patch(STOCK + CLAIM, patch("L3", body), witnesses=PROOFS)
            self.assertTrue(result.reasons[0].startswith("insufficient-layer:"), result.reasons)
        surface = 'let n = 1 if n == 1 { view tom ore as count in { log "ok" } }'
        self.assertEqual(apply_live_patch(STOCK, patch("L3", surface)).status, "promoted")

    def test_law_declarations_are_transactional(self):
        proofs = "with witness(w), witness(x)"
        body = 'world village actor tom rule tax "levy" proc levy() { propose tax by tom as rate }'
        program = patch("L1", body, proofs)
        result = apply_live_patch(program, patch("L2", "call levy()").replace("amend p ", "amend next "),
                                  witnesses=patch_proofs(body), regression=lambda candidate, base: True)
        self.assertEqual(result.status, "promoted", result.reasons)
        self.assertEqual(result.world.proposals["rate"].expression, "tax")
        for effect in ("gate threshold 1", "source coal budget 4"):
            candidate = effect + " forge missing by tom"
            failed = c.run(patch("L1", candidate, proofs), witnesses=patch_proofs(candidate))
            self.assertEqual(failed.patches["p"].status, "quarantined")
            self.assertIsNone(failed.gate)
            self.assertFalse(failed.sources)

    def test_gate_amendment_and_rollback(self):
        body = "gate threshold 1"
        two = "with witness(w), witness(x)"
        three = two + ", witness(y)"
        for layer in ("L3", "L2"):
            for decl in (body, "world w", "actor a", 'rule r "law"', "opposes 1, 2"):
                world = c.run(patch(layer, decl))
                self.assertEqual(world.errors[-1].code, "declaration-in-amend:")
        source = "gate threshold 3 " + CLAIM
        for proofs, reason in (("", "missing-evidence:"), (two, "below-threshold:")):
            world = c.run(source + patch("L1", body, proofs), witnesses=patch_proofs(body))
            self.assertTrue(world.patches["p"].reasons[0].startswith(reason))
            self.assertEqual(world.gate, 3)
        world = c.run(source + patch("L1", body, three) + ONE.replace("witness(w)", "witness(z)"),
                      witnesses={**patch_proofs(body), "z": {"registrar": "z", "about": ["q"]}})
        self.assertIn("q", world.facts)
        restored = persistence.deserialize_world(persistence.serialize_world(world))
        self.assertEqual(restored.gate, 1)
        with self.assertRaisesRegex(c.ProgramError, "subsequent activity"):
            rollback_patch(restored, "p")
        self.assertIn("q", restored.facts)


if __name__ == "__main__":
    unittest.main()
