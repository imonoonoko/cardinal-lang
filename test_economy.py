"""S2 economy conservation: recipes, worth, transfer/discard, source/draw."""
import random
import unittest

import cardinal as c
import persistence as p


class EconomyTests(unittest.TestCase):
    def test_forge_with_exact_stock(self):
        world = c.run("recipe smelt consumes ore x2, tin x2 produces bar\n"
                      "setup { hold a ore x2 hold a tin x2 }\n"
                      "forge smelt by a")
        self.assertEqual(world.inventory,
                         {("a", "ore"): 0, ("a", "tin"): 0, ("a", "bar"): 1})

    def test_forge_with_one_unit_short(self):
        with self.assertRaisesRegex(c.TypeError, "unbacked-forge: a lacks tin x2"):
            c.run("recipe smelt consumes ore x2, tin x2 produces bar\n"
                  "setup { hold a ore x2 hold a tin x1 }\n"
                  "forge smelt by a")

    def test_unknown_and_inline_forge_rejected(self):
        with self.assertRaisesRegex(c.TypeError, "unknown-recipe:"):
            c.run("setup { hold a ore x1 }\nforge nope by a")
        with self.assertRaisesRegex(c.TypeError, "inline-forge:"):
            c.run("setup { hold a ore x1 }\nforge consumes ore x1 produces bar x1 by a")

    def test_worth_conservation(self):
        with self.assertRaisesRegex(c.TypeError, "conservation-violation:"):
            c.run("worth ore = 1\nworth bar = 5\n"
                  "recipe r consumes ore x1 produces bar x1\n"
                  "setup { hold a ore x1 }\nforge r by a")
        with self.assertRaisesRegex(c.TypeError, "conservation-violation: incomplete"):
            c.run("worth ore = 2\nrecipe r consumes ore x1 produces bar x1\n"
                  "setup { hold a ore x1 }\nforge r by a")
        world = c.run("worth ore = 5\nworth bar = 3\n"
                      "recipe r consumes ore x1 produces bar x1\n"
                      "setup { hold a ore x1 }\nforge r by a")
        self.assertEqual(world.inventory["a", "bar"], 1)
        # Undeclared-worth materials are bound only by the recipe.
        world = c.run("recipe r consumes ore x1 produces bar x9\n"
                      "setup { hold a ore x1 }\nforge r by a")
        self.assertEqual(world.inventory["a", "bar"], 9)

    def test_hold_in_amend_quarantined(self):
        for body in ("setup { hold tom ore x9 }", "hold tom ore x9"):
            world = c.run("amend p layer L2 by tom origin user {\n " + body + "\n}")
            self.assertEqual(world.patches["p"].status, "quarantined")
            self.assertIn("hold-in-amend:", world.patches["p"].reasons[0])
            self.assertEqual(world.inventory["tom", "ore"], 0)

    def test_draw_budget(self):
        world = c.run("source ore budget 3\ndraw ore x2 from source by a\ndraw ore x1 from source by a")
        self.assertEqual(world.inventory["a", "ore"], 3)
        self.assertEqual(world.sources["ore"], {"budget": 3, "drawn": 3})
        with self.assertRaisesRegex(c.ProgramError, "source-budget-exceeded:"):
            c.run("source ore budget 2\ndraw ore x2 from source by a\ndraw ore x1 from source by a")
        with self.assertRaisesRegex(c.TypeError, "undeclared-source:"):
            c.run("draw ore x1 from source by a")
        restored = p.deserialize_world(p.serialize_world(world))
        self.assertEqual(p.world_hash(restored), p.world_hash(world))
        self.assertEqual(restored.sources, world.sources)
        self.assertEqual(restored.recipes, world.recipes)

    def test_transfer(self):
        world = c.run("setup { hold a ore x3 }\ntransfer ore x2 from a to b")
        self.assertEqual((world.inventory["a", "ore"], world.inventory["b", "ore"]), (1, 2))
        with self.assertRaisesRegex(c.TypeError, "unbacked-transfer:"):
            c.run("setup { hold a ore x1 }\ntransfer ore x2 from a to b")
        with self.assertRaisesRegex(c.TypeError, "invalid-transfer:"):
            c.run("setup { hold a ore x1 }\ntransfer ore x1 from a to a")

    def test_discard(self):
        world = c.run("setup { hold a ore x2 }\ndiscard ore x1 by a")
        self.assertEqual(world.inventory["a", "ore"], 1)
        self.assertTrue(any(entry.get("discarded") == {"actor": "a", "material": "ore", "count": 1}
                            for entry in world.log))
        with self.assertRaisesRegex(c.TypeError, "unbacked-discard:"):
            c.run("discard ore x1 by a")

    def test_property_invariants(self):
        rng = random.Random(20261206)
        for case in range(60):
            holds = rng.randint(1, 6)
            budget = rng.randint(1, 4)
            drawn = rng.randint(0, budget)
            lines = ["worth ore = 2", "worth bar = 2",
                     "recipe make consumes ore x1 produces bar x1",
                     f"source ore budget {budget}",
                     f"setup {{ hold a ore x{holds} }}"]
            if drawn:
                lines.append(f"draw ore x{drawn} from source by a")
            stock = holds + drawn
            bars = 0
            ops = []
            for _ in range(rng.randint(0, 5)):
                kind = rng.choice(["forge", "transfer", "discard"])
                if kind == "forge" and stock >= 1:
                    ops.append("forge make by a"); stock -= 1; bars += 1
                elif kind == "transfer" and stock >= 1:
                    ops.append("transfer ore x1 from a to b"); stock -= 1
                elif kind == "discard" and bars >= 1:
                    ops.append("discard bar x1 by a"); bars -= 1
            world = c.run("\n".join(lines + ops))
            total = sum(world.inventory.values())
            self.assertLessEqual(total, holds + drawn, f"case {case}")
            worth_total = sum(world.inventory[holder, mat] * world.worth[mat]
                              for (holder, mat) in world.inventory if mat in world.worth)
            self.assertLessEqual(worth_total, 2 * (holds + drawn), f"case {case}")


if __name__ == "__main__":
    unittest.main()
