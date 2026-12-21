import unittest

from cardinal import ProgramError, run
from persistence import replay_world, run_with_replay, world_hash


class DebugTraceTests(unittest.TestCase):
    def test_debug_statements_are_rejected(self):
        for keyword in ("breakpoint", "trace", "debug", "step"):
            with self.subTest(keyword=keyword):
                with self.assertRaisesRegex(ProgramError, rf"unknown statement: {keyword}\b"):
                    run(keyword)

    def test_statement_trace_and_replay(self):
        source = "let n = 7"
        world, replay_log = run_with_replay(source)
        self.assertIn({"line": 1, "statement": source}, world.log)
        self.assertEqual(world_hash(world), world_hash(replay_world(replay_log)))


if __name__ == "__main__":
    unittest.main()
