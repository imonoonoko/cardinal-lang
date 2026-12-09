import unittest

import cardinal as c


class RepeatNegativeTests(unittest.TestCase):
    def test_computed_negative(self):
        for proposal in ("q[i]", "q"):
            with self.subTest(proposal=proposal):
                source = f"repeat (1-2) as i {{ propose i by gm as {proposal} }}"
                c.typecheck(source)
                with self.assertRaisesRegex(c.ProgramError, "repeat-count: negative count -1"):
                    c.run(source)

    def test_literal_negative(self):
        for proposal in ("q[i]", "q"):
            with self.subTest(proposal=proposal):
                source = f"repeat -3 as i {{ propose i by gm as {proposal} }}"
                with self.assertRaisesRegex(c.TypeError, "repeat-count: negative literal"):
                    c.typecheck(source)
