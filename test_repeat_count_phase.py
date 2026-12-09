"""Repeat counts through the public typechecker and interpreter (SPEC §4.25)."""
import unittest

import cardinal as c


class RepeatCountPhaseTests(unittest.TestCase):
    def test_negative_values_at_runtime(self):
        for count, setup in (("(1-2)", ""), ("n", "let n = count(gm, ore)-1 ")):
            for pid in ("q[i]", "q"):
                with self.subTest(count=count, pid=pid):
                    source = f"{setup}repeat {count} as i {{ propose i by gm as {pid} }}"
                    c.typecheck(source)
                    with self.assertRaisesRegex(c.ProgramError, r"repeat-count: negative count -1$"):
                        c.run(source)

    def test_negative_literals_at_typecheck(self):
        for pid in ("q[i]", "q"):
            with self.subTest(pid=pid):
                source = f"repeat -3 as i {{ propose i by gm as {pid} }}"
                with self.assertRaisesRegex(c.TypeError, r"repeat-count: negative literal$"):
                    c.typecheck(source)

    def test_folded_positive_count(self):
        plain = """if i == 0 { propose i by gm as q0 }
                   else if i == 1 { propose i by gm as q1 }
                   else { propose i by gm as q2 }"""
        for body in ("propose i by gm as q[i]", plain):
            with self.subTest(body=body):
                world = c.run(f"repeat (1+2) as i {{ {body} }}")
                self.assertEqual({pid: p.value for pid, p in world.proposals.items()},
                                 {"q0": 0, "q1": 1, "q2": 2})


if __name__ == "__main__":
    unittest.main()
