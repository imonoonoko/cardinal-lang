import unittest

from cardinal import ProgramError, run
from persistence import world_hash


class HostBoundaryTests(unittest.TestCase):
    def test_io_statements_are_rejected(self):
        for keyword in ("print", "read", "input", "output", "write"):
            with self.subTest(keyword=keyword):
                with self.assertRaisesRegex(ProgramError, rf"unknown statement: {keyword}\b"):
                    run(f'{keyword} "message"')

    def test_host_evidence_controls_promotion(self):
        source = ('propose quest("deliver wheat") by tom as q1\n'
                  'promote q1 when evidence >= 2 with witness(milla), log_ref(#event42)')
        about_q1 = {"about": ("q1",)}
        witnesses = {"milla": dict(about_q1, registrar="milla")}
        for events, expected in (({}, "quarantined"), ({"event42": dict(about_q1, registrar="event42")}, "promoted")):
            with self.subTest(events=events):
                world = run(source, witnesses=witnesses, events=events)
                self.assertEqual(world.proposals["q1"].status, expected)
                self.assertEqual(world_hash(world), world_hash(run(source, witnesses=witnesses, events=events)))


if __name__ == "__main__":
    unittest.main()
