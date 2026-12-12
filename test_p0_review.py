import unittest

import cardinal as c
import persistence as p


class EvidenceReview(unittest.TestCase):
    def test_c01_material_is_specific_and_preserves_inventory(self):
        world = c.run('gate threshold 1 setup { hold pip ore x1 } '
                      'propose claim("ore proves dragons exist") by pip as unrelated '
                      'promote unrelated when evidence with material(ore) '
                      'propose claim("ore exists") by pip as first '
                      'promote first when evidence with material(ore) '
                      'propose claim("ore exists") by pip as again '
                      'promote again when evidence with material(ore)')
        self.assertEqual(set(world.facts), {"first", "again"})
        self.assertEqual(world.inventory["pip", "ore"], 1)

    def test_c02_self_registered_events(self):
        world = c.run('gate threshold 1 propose true by pip as q '
                      'promote q when evidence with log_ref(#evt)',
                      events={"evt": {"about": ["q"], "registrar": "pip"}})
        self.assertEqual(world.errors[0].code, "self-evidence:")
        self.assertFalse(world.facts)

    def test_c03_one_registrar_two_witnesses(self):
        world = c.run('propose true by pip as q promote q when evidence with witness(a), witness(b)',
                      witnesses={w: {"about": ["q"], "registrar": "ann"} for w in "ab"})
        self.assertEqual(world.errors[0].detail, "count=1 < threshold=2")
        self.assertFalse(world.facts)

    def test_scalar_expression_value_and_provenance(self):
        registry = {"eye": {"about": ["q"], "registrar": "ann", "expression": "v", "claim": 1}}
        for value in (1, 999):
            world = c.run(f'gate threshold 1 let v = {value} propose v by pip as q '
                          'promote q when evidence with witness(eye)', witnesses=registry)
            self.assertEqual(bool(world.facts), value == 1)
            if value == 1:
                self.assertEqual(world.fact_provenance["q"]["observations"]["eye"]["registrar"], "ann")

    def test_registration_requires_registrar(self):
        with self.assertRaisesRegex(ValueError, "missing-registrar"):
            c.run('', witnesses={"eye": {"about": ["q"]}})


class WorldLawReview(unittest.TestCase):
    def test_c05_resume_cannot_create_economy(self):
        for law in ("source gem budget 1000000", "recipe mint consumes ore produces gem", "worth gem = 1"):
            with self.subTest(law=law):
                world = c.run("propose true by pip as existing")
                before = p.world_hash(world)
                with self.assertRaisesRegex(c.TypeError, "declaration-in-amend"):
                    c.resume(world, law)
                self.assertEqual(p.world_hash(world), before)

    def test_g1_worth_cannot_invalidate_existing_recipe(self):
        world = c.run("worth ore = 10 worth gem = 1 recipe mint consumes ore produces gem x10 setup { hold a ore x2 } forge mint by a")
        before = p.world_hash(world)
        with self.assertRaisesRegex(c.TypeError, "declaration-in-amend"):
            c.resume(world, "worth ore = 1")
        self.assertEqual(p.world_hash(world), before)
        c.resume(world, "forge mint by a")
        self.assertEqual(world.inventory["a", "gem"], 20)

    def test_g2_omitted_grants_allow_explicit_empty_denies(self):
        source = "requires witnesses propose true by pip as q promote q when evidence with witness(a), witness(b)"
        registry = {w: {"about": ["q"], "registrar": w} for w in "ab"}
        for execute in (c.run, lambda src, **kw: c.resume(c.run(""), src, **kw)):
            self.assertIn("q", execute(source, witnesses=registry).facts)
            with self.assertRaises(c.CapabilityError):
                execute(source, witnesses=registry, grants=set())

    def test_numbered_hash_and_threshold_survive_restore(self):
        src = "propose true by pip as q"
        world = c.run(src, numbered_instances=["q"])
        self.assertNotEqual(p.world_hash(world), p.world_hash(c.run(src)))
        restored = p.deserialize_world(p.serialize_world(world))
        c.resume(restored, "promote q when evidence with witness(a), witness(b)",
                 witnesses={w: {"about": ["q"], "registrar": w} for w in "ab"})
        self.assertEqual(restored.errors[-1].detail, "count=2 < threshold=5")

    def test_rules_and_dependencies_survive_restore(self):
        source = ('setup { hold a ore x1 } func positive(n:int):bool=n>0 '
                  'rule held "" { held(m) :- stock(_,m,n), positive(n) }')
        world = p.deserialize_world(p.serialize_world(c.run(source)))
        c.resume(world, 'propose listof held by a as q')
        self.assertEqual(world.proposals["q"].value, ["ore"])
        with self.assertRaisesRegex(c.TypeError, "requires L1"):
            c.resume(world, 'func positive(n:int):bool=false')
