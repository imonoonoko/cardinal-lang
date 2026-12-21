"""Observable testability boundaries in SPEC §4.36."""
import unittest

import cardinal as c


class NoAssert(unittest.TestCase):
    def test_assert_is_unknown(self):
        with self.assertRaisesRegex(c.ProgramError, 'unknown statement: assert'):
            c.run('assert count(stray, iron) >= 0')

    def test_status_confirms_recovery(self):
        world = c.run('propose 1 by tom as q '
                      'promote q when evidence with witness(missing)')
        self.assertEqual(world.proposals['q'].status, 'quarantined')
        c.resume(world, 'if status of q == "promoted" { log "too early" } '
                 'if status of q == "quarantined" { log "isolated" } '
                 'revive q when evidence with witness(a), witness(b) '
                 'if status of q == "promoted" { log "recovered" }',
                 witnesses={w: {"registrar": w, 'about': ('q',)} for w in ('a', 'b')})
        self.assertIn('q', world.facts)
        self.assertNotIn('too early', [entry.get('message') for entry in world.log])
        self.assertEqual(world.log[-1]['message'], 'recovered')


if __name__ == '__main__':
    unittest.main()
