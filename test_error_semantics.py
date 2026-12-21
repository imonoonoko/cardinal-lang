"""Observable error and recovery paths in SPEC §4.34."""
import unittest

import cardinal as c


class ErrorSemantics(unittest.TestCase):
    def test_capture_syntax_is_unknown(self):
        for keyword in ('try', 'attempt'):
            with self.subTest(keyword=keyword), self.assertRaisesRegex(
                    c.ProgramError, 'unknown statement: ' + keyword):
                c.run(keyword + ' { log "x" }')

    def test_missing_evidence_then_revive(self):
        world = c.run('propose 1 by tom as q '
                      'promote q when evidence with witness(missing) log "after"')
        error = c.VerifyError('missing-evidence:', 'q', 'missing')
        self.assertEqual(world.errors, [error])
        self.assertEqual(world.log[-2]['error'], error)
        self.assertEqual(world.log[-1]['message'], 'after')
        self.assertEqual(world.proposals['q'].status, 'quarantined')
        self.assertNotIn('q', world.facts)
        c.resume(world, 'if status of q == "quarantined" { log "isolated" } '
                 'revive q when evidence with witness(a), witness(b)',
                 witnesses={w: {"registrar": w, 'about': ('q',)} for w in ('a', 'b')})
        self.assertEqual(world.proposals['q'].status, 'promoted')
        self.assertIn('q', world.facts)

    def test_runtime_division_aborts_run(self):
        source = 'log "started" let n = 1 / count(nobody, nothing)'
        c.typecheck(source)
        with self.assertRaisesRegex(c.ProgramError, 'division by zero') as caught:
            c.run(source)
        self.assertIs(type(caught.exception), c.ProgramError)

    def test_type_mismatch_precedes_execution(self):
        world = c.run('')
        with self.assertRaisesRegex(c.TypeError, 'type-mismatch:'):
            c.resume(world, 'log "started" let n = 1 + true')
        self.assertEqual(world.log, [])

    def test_host_limits_and_capabilities(self):
        with self.assertRaisesRegex(c.LimitError, 'limit-exceeded: steps'):
            c.run('log "a" log "b"', limits={'steps': 1})
        with self.assertRaisesRegex(c.CapabilityError, 'missing-capability: events'):
            c.run('requires events', grants=set())

    def test_generation_failure_continues(self):
        class FailingProvider(c.MockProvider):
            def invent(self, seed, actor):
                raise c.GenerationError('no invention')

        world = c.run('author { invent 1 by tom as q } log "after"', provider=FailingProvider())
        error = c.VerifyError('generation-failed:', 'q', 'no invention')
        self.assertEqual(world.proposals['q'].status, 'quarantined')
        self.assertEqual(world.errors, [error])
        self.assertEqual(world.log[0]['error'], error)
        self.assertEqual(world.log[-1]['message'], 'after')


if __name__ == '__main__':
    unittest.main()
