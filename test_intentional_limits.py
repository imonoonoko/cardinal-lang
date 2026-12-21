import unittest

from cardinal import ProgramError, run
from persistence import world_hash


class IntentionalLimitsTests(unittest.TestCase):
    def test_assignment_is_absent(self):
        for statement in ("x = 2", "x += 1"):
            with self.subTest(statement=statement):
                with self.assertRaisesRegex(ProgramError, r"line 2: unknown statement"):
                    run(f"let x = 1\n{statement}")

    def test_unrestricted_loop_and_parallel_statements_are_absent(self):
        for source in ("while true { }", "for i in 3 { }", "parallel { }", "spawn foo"):
            with self.subTest(source=source):
                with self.assertRaisesRegex(ProgramError, "unknown statement"):
                    run(source)

    def test_bounded_repeat_under_both_host_strategies(self):
        source = "repeat 2 { emit ping }"
        world = run(source)
        self.assertEqual([entry["event"] for entry in world.log if "event" in entry],
                         ["ping", "ping"])
        self.assertEqual(world_hash(world), world_hash(run(source, parallel=True, workers=2)))


if __name__ == "__main__":
    unittest.main()
