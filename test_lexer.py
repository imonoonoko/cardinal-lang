"""Identifier boundaries and subtraction through the Cardinal lexer and runtime."""
import unittest

import cardinal as c


class HyphenTests(unittest.TestCase):
    def test_token_boundaries(self):
        for source, expected in (
            ("my-count-_X2", ["my-count-_X2"]),
            ("my-count-12", ["my-count", "-", "12"]),
            ("n- x", ["n", "-", "x"]),
            ("n-", ["n", "-"]),
            ("1-2", ["1", "-", "2"]),
        ):
            with self.subTest(source=source):
                self.assertEqual([t.text for t in c._tokens(source) if t.kind != "EOF"], expected)

    def test_proposal_values(self):
        bindings = "let n = 3\nlet my-count = 10\nlet xs = [5, 6, 7]\n"
        for expr, expected in (
            ("n-1", 2), ("n - 1", 2), ("my-count", 10),
            ("my-count-1", 9), ("my-count - 1", 9),
            ("1-2", -1), ("2*-3", -6), ("(0-5)", -5), ("-7 % 2", -1),
            ("count(pip, ore)-1", -1), ("xs[n-1]", 7),
            ('"mithril-blade-102"', "mithril-blade-102"),
        ):
            with self.subTest(expr=expr):
                world = c.run(bindings + f"propose {expr} by pip as p")
                self.assertEqual(world.proposals["p"].value, expected)

    def test_name_subtraction(self):
        bindings = "let x-val = 10\nlet y-val = 4\n"
        with self.assertRaisesRegex(c.TypeError, "undeclared rule: x-val-y-val"):
            c.run(bindings + "propose x-val-y-val by pip as p")
        world = c.run(bindings + "propose x-val - y-val by pip as p")
        self.assertEqual(world.proposals["p"].value, 6)

    def test_actor(self):
        world = c.run("actor ana-maria\npropose 1 by ana-maria as p")
        self.assertEqual(world.proposals["p"].actor, "ana-maria")

    def test_promotion_threshold(self):
        world = c.run("let n = 4\npropose 1 by pip as p\n"
                      "promote p when evidence >= n-1 with witness(milla)",
                      witnesses={"milla": {"registrar": "milla", "about": ("p",)}})
        self.assertEqual(world.errors[0].detail, "count=1 < threshold=3")


if __name__ == "__main__":
    unittest.main()
