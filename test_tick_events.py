"""T1 scheduling through the public interpreter and persistence APIs."""
import json
import unittest

import cardinal as c
import persistence as p


class TickEventsTests(unittest.TestCase):
    def test_copy_equivalence_and_determinism(self):
        prefix = 'setup { hold a ore x4 } on done { log "done" } '
        body = 'discard ore by a emit done'
        for expanded, manual in [
            (f'repeat 2 {{ {body} }}', f'{body} {body}'),
            (f'tick 2 {{ {body} }}', f'tick {{ {body} }} tick {{ {body} }}'),
            (f'tick 2 {{ {body} }}', f'repeat 2 {{ tick {{ {body} }} }}'),
        ]:
            source = prefix + expanded
            # Same source line for copies: location is part of the audit log.
            for other in (prefix + manual, source):
                left, right = c.run(source), c.run(other)
                self.assertEqual(left.log, right.log)
                overhead = 2 if other != source and not manual.startswith("repeat") else 0
                self.assertEqual(left.usage["steps"], right.usage["steps"] + overhead)
                right.usage["steps"] += overhead
                self.assertEqual(p.world_hash(left), p.world_hash(right))

    def test_count_at_entry_and_scope(self):
        world = c.run('setup { hold a ore x3 } view a ore as n in { repeat n { let x = n } } '
                      'repeat count(a, ore) { discard ore by a } '
                      'repeat rng(4) % 3 {} repeat 0 { emit never }')
        self.assertEqual(world.inventory['a', 'ore'], 0)
        self.assertFalse(world.rng_log)
        self.assertFalse(world.rng_state)
        self.assertFalse(any('event' in e for e in world.log))
        with self.assertRaisesRegex(c.TypeError, 'scope-escape:'):
            c.run('repeat 2 { let x = 1 } let y = x')
        with self.assertRaisesRegex(c.TypeError, 'borrow-violation:'):
            c.typecheck('view a ore as n in { repeat 0 { discard ore by a } }')

    def test_count_errors(self):
        for count in ('-2', 'false', '"two"', '1 < 2'):
            with self.subTest(count=count), self.assertRaisesRegex(c.TypeError, 'repeat-count:'):
                c.typecheck(f'repeat {count} {{}}')
        with self.assertRaisesRegex(c.ProgramError, 'repeat-count:') as caught:
            c.run('let n = -1 tick n {}')
        self.assertIs(type(caught.exception), c.ProgramError)
        for prefix, count, error in [('', 'claim("x")', 'condition-claim:'),
                                     ('rule r "x"', 'r', 'condition-rule:')]:
            with self.assertRaisesRegex(c.TypeError, error):
                c.typecheck(f'{prefix} repeat {count} {{}}')
        with self.assertRaisesRegex(c.TypeError, 'undefined-name:'):
            c.typecheck('repeat 0 { let x = unknown }')

    def test_delivery_rounds_and_nested_ticks(self):
        world = c.run('''
            emit first emit second emit unhandled
            on first { emit later tick { log "first" } log "first-end" }
            on second { log "second" }
            on later { log "later" }
            tick { log "before" tick {} log "after" }
            emit second log "end"
        ''')
        timeline = [e.get('message') or e.get('tick_count') or e.get('event') for e in world.log]
        self.assertEqual(timeline, ['first', 'second', 'unhandled', 'before', 1, 'later',
                                    'first', 2, 'first-end', 'second', 'later', 'after', 3,
                                    'second', 'end', 'second'])
        self.assertEqual(world.tick_count, 3)
        self.assertFalse(world.errors)

    def test_placement_and_reserved_names(self):
        for source, error in [('on a {} on a {}', 'repeated-handler:'),
                              ('on a { if true { amend x layer L2 by a origin ai {} } }', 'handler'),
                              ('on a { author {} }', 'author-effect-in-runtime:'),
                              ('on a { setup {} }', 'handler'),
                              ('on a { repeat 0 { actor b } }', 'handler'),
                              ('if true { on a {} }', 'top level'),
                              ('emit line001', 'reserved-event:'),
                              ('on line42 {}', 'reserved-event:'),
                              ('author { emit x }', 'runtime-effect-in-author:'),
                              ('setup { emit x }', 'only hold'),
                              ('proc f() { repeat 0 { call f() } }', 'recursive-proc:')]:
            with self.subTest(source=source), self.assertRaisesRegex(c.TypeError, error):
                c.typecheck(source)
        with self.assertRaises(c.ProgramError):
            c.typecheck('while true {}')
        w = c.run('proc f(n: int) { if true { repeat n { emit x } } } '
                  'on x { repeat 2 { log "ok" } } call f(2)')
        self.assertEqual([e['message'] for e in w.log if 'message' in e], ['ok'] * 4)

    def test_handler_declaration_before_setup(self):
        w = c.run('on spend { discard ore by a } setup { hold a ore x1 } '
                  'emit spend tick {} propose count(a, ore) by a as remaining')
        self.assertEqual(w.proposals['remaining'].value, 0)

    def test_trial_queue_isolation(self):
        w = c.run('on x { log "handled" } emit x '
                  'amend bad layer L2 by a origin user { tick {} emit x let zero=0 let n=1/zero } '
                  'amend good layer L2 by a origin user { emit x tick {} }',
                  limits={'steps': 1000})
        self.assertEqual(w.patches['bad'].status, 'quarantined')
        self.assertEqual(w.patches['good'].status, 'promoted')
        self.assertEqual(w.tick_count, 0)
        self.assertEqual([e['message'] for e in w.log if 'message' in e], ['handled'] * 2)
        self.assertEqual(p.deserialize_world(p.serialize_world(w)), w)

    def test_evidence_and_handler_failure(self):
        source = ('gate threshold 1 propose 1 by a as p '
                  'on proof { promote p when evidence with log_ref(#proof) } '
                  'on next { log "continued" } emit proof emit next')
        world = c.run(source)
        self.assertEqual(world.proposals['p'].status, 'quarantined')
        self.assertEqual(world.errors[0].code, 'missing-evidence:')
        self.assertEqual(world.log[-1]['message'], 'continued')
        self.assertIn('p', c.run(source, events={'proof': {"registrar": 'proof', 'about': ['p']}}).facts)

    def test_limits_and_trials(self):
        for source in ['repeat 999999999 { log "x" }', 'on x { tick { emit x } } emit x']:
            failures = []
            for _ in range(2):
                with self.assertRaisesRegex(c.LimitError, 'limit-exceeded:') as caught:
                    c.run(source, limits={'steps': 7})
                failures.append(caught.exception.diagnostic())
            self.assertEqual(*failures)
        for body in ['repeat 20 { tick {} }', 'emit x tick {}']:
            w = c.run('on x { emit x } amend p layer L2 by a origin user { ' + body + ' }',
                      limits={'steps': 6})
            self.assertEqual(w.patches['p'].status, 'quarantined')
            self.assertEqual(w.patches['p'].reasons, ['limit-exceeded: steps exceeded 6'])
            self.assertEqual((w.tick_count, w.usage['steps']), (0, 7))

    def test_resume_restore_replay(self):
        world, log = p.run_with_replay('tick { tick {} }')
        restored = p.deserialize_world(p.serialize_world(world))
        self.assertEqual(restored.tick_count, 2)
        p.resume_with_replay(restored, log, 'emit a on a { tick 2 {} }')
        self.assertEqual(restored.tick_count, 4)
        self.assertEqual(restored, p.replay_world(p.deserialize_replay_log(p.serialize_replay_log(log))))
        old = json.loads(p.serialize_world(c.World()))
        del old['world']['tick_count']
        with self.assertRaises(ValueError):
            p.deserialize_world(json.dumps(old))


if __name__ == '__main__':
    unittest.main()
