"""W2 indexed proposal names through the public checker and interpreter."""
import unittest

import cardinal as c


class IndexedRepeatTests(unittest.TestCase):
    def test_body_and_decimal_names(self):
        world = c.run("repeat 12 as i { propose i by gm as q[i+1] } "
                      "quarantine q10 because \"tested\"")
        self.assertEqual([(pid, p.value) for pid, p in world.proposals.items()],
                         [(f"q{i+1}", i) for i in range(12)])
        self.assertEqual(world.proposals["q10"].status, "quarantined")

    def test_collision(self):
        indexed = "repeat 1 as i { propose i by gm as q[i] }"
        handwritten = "propose 0 by gm as q0"
        for parts in ((indexed, handwritten), (handwritten, indexed)):
            with self.subTest(parts=parts), self.assertRaisesRegex(c.ProgramError, "repeated proposal q0"):
                c.run(" ".join(parts))

    def test_author_time_diagnostics(self):
        for expr in ("-1", "2-3", "1-i", "true", '"1"', "rng(1)"):
            with self.subTest(expr=expr), self.assertRaisesRegex(c.TypeError, "proposal-index:"):
                c.typecheck(f"repeat 3 as i {{ propose 1 by gm as q[{expr}] }}")

    def test_shadowing(self):
        world = c.run("""let i = 7
            repeat 2 as i {
                let outer = i
                repeat 2 as i { propose i by gm as inner[outer*2+i] }
                propose i by gm as outer[i]
            }
            propose i by gm as final""")
        self.assertEqual([(p, v.value) for p, v in world.proposals.items()],
                         [("inner0", 0), ("inner1", 1), ("outer0", 0),
                          ("inner2", 0), ("inner3", 1), ("outer1", 1), ("final", 7)])
        with self.assertRaisesRegex(c.TypeError, "scope-escape: i"):
            c.typecheck("repeat 0 as i {} let n=i")

    def test_runtime_count(self):
        w = c.run("""setup { hold a ore x3 }
            repeat count(a, ore) as i {
                discard ore by a
                propose i by a as q[i+1]
            }""")
        self.assertEqual(list(w.proposals), ["q1", "q2", "q3"])
        self.assertEqual(w.inventory["a", "ore"], 0)

    def test_lexical_initializers(self):
        w = c.run("let n=4 tick { let n=n+1 propose n by gm as q[n] }")
        self.assertEqual(w.proposals["q5"].value, 5)

    def test_accounting_and_rng(self):
        expanded = " ".join(f"propose rng(7)+{i} by gm as q{i*2}" for i in range(5))
        indexed = "repeat 5 as i { propose rng(7)+i by gm as q[double(i)] }"
        prefix = "func double(x:int):int=x*2 "
        a, b = [c.run(prefix + body) for body in (expanded, indexed)]
        self.assertEqual([(k,p.value) for k,p in a.proposals.items()],
                         [(k,p.value) for k,p in b.proposals.items()])
        self.assertEqual((dict(a.usage, steps=a.usage["steps"] + 5), a.rng_log, a.rng_state), (b.usage, b.rng_log, b.rng_state))


if __name__ == "__main__":
    unittest.main()
