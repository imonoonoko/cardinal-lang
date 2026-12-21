"""U3 effect declarations and load-time capabilities through the public APIs."""
import hashlib
import unittest

import cardinal as c
import persistence as p
from formatter import format_source
from livepatch import apply_live_patch


STOCK = 'worth ore = 1 worth bar = 1 recipe make consumes ore produces bar setup { hold tom ore x1 } '
CLAIM = 'propose 1 by tom as q promote q when evidence with witness(w), witness(x)'
PROOFS = {w: {"registrar": w, "about": ("p", "q")} for w in ("w", "x")}


class Effects(unittest.TestCase):
    def test_inference_and_bounds(self):
        for prefix, body, atoms in [(STOCK, 'forge make by tom', 'forge'),
                                    ('', CLAIM, 'propose, promote'), ('', 'log "ok"', '')]:
            plain = f'{prefix}proc f() {{ {body} }} call f()'
            expected = c.run(plain, witnesses=PROOFS)
            for declared in (atoms, ', '.join(filter(None, (atoms, 'rng', 'author')))):
                source = plain.replace('f() {', f'f() effects {{ {declared} }} {{')
                self.assertEqual(c.run(source, witnesses=PROOFS), expected)

    def test_missing_effects(self):
        for atom, body in [('forge', 'forge make by tom'), ('propose', 'propose 1 by tom as q'),
                           ('promote', 'quarantine q because "x"'), ('rng', 'let x = rng(5)'),
                           ('rng', 'if rng(2) == 1 {}'), ('rng', 'repeat rng(4) {}'),
                           ('rng', 'promote q when evidence >= rng(5) with material(m)'),
                           ('rng', 'call helper([rng(2)])')]:
            for source in [f'proc f() effects {{}} {{ {body} }}',
                           f'proc f() effects {{}} {{ call g() }} proc g() {{ {body} }}']:
                if body.startswith("promote "):
                    source = source.replace("effects {}", "effects { promote }")
                with self.subTest(source=source), self.assertRaisesRegex(
                        c.TypeError, f'undeclared-effect: proc f uses {atom} but does not declare it'):
                    c.typecheck(source)
        c.run('proc f() { let x = rng(5) } call f()')
        c.run('actor effects let requires = 1 proc f(rng:int) effects {} { let x = rng } call f(2)')
        for atoms, code in [('bad', 'unknown-effect'), ('rng, rng', 'repeated-effect')]:
            with self.assertRaisesRegex(c.TypeError, code + ':'):
                c.typecheck(f'proc f() effects {{ {atoms} }} {{}}')

    def test_author(self):
        for annotation in ('author', 'effects { author }'):
            proc = f'proc f() {annotation} {{ invent 1 by tom as q }} '
            self.assertIn('q', c.run(proc + 'author { call f() }').proposals)
            with self.assertRaisesRegex(c.TypeError, 'author-effect-in-runtime:'):
                c.typecheck(proc + 'call f()')
        for annotation, code in [('effects { forge }', 'author-effect-in-runtime'),
                                 ('effects { author } author', 'repeated-effect-declaration'),
                                 ('author effects {}', 'repeated-effect-declaration')]:
            with self.assertRaisesRegex(c.TypeError, code + ':'):
                c.typecheck(f'proc f() {annotation} {{ invent 1 by tom as q }}')

    def test_author_rng_bound(self):
        body = '{ invent rng(2) by tom as q }'
        call = ' author { call f() }'
        with self.assertRaisesRegex(c.TypeError, 'undeclared-effect: proc f uses rng'):
            c.typecheck('proc f() effects { author } ' + body)
        expected = c.run('author { invent rng(2) by tom as q }')
        for annotation in ('author', 'effects { author, rng }'):
            with self.subTest(annotation=annotation):
                result = c.run(f'proc f() {annotation} ' + body + call)
                self.assertIn('q', result.proposals)
                self.assertEqual(result.proposals, expected.proposals)
                self.assertEqual(result.rng_state, expected.rng_state)

    def test_functions(self):
        c.run('func f(x:int):int=x+1 proc g() effects {} { let x = map([f(1)], f) } call g()')

    def test_amend(self):
        for annotation in ('', 'effects { forge }'):
            base = STOCK + f'proc f() {annotation} {{ forge make by tom }} '
            for layer, status in [('L2', 'promoted'), ('L3', 'quarantined')]:
                patch = c.run(base + f'amend p layer {layer} by tom origin user {{ call f() }}').patches['p']
                self.assertEqual(patch.status, status)
                if layer == 'L3':
                    self.assertIn('insufficient-layer:', patch.reasons[0])
        src = ('amend p layer L1 by tom origin user with witness(w), witness(x) '
               '{ proc f() effects {} { forge make by tom } }')
        binding = {"about": ["p"], "expression": "{ proc f() effects { } { forge make by tom } }"}
        patch = c.run(src, witnesses={w: dict(binding, registrar=w) for w in PROOFS}).patches['p']
        self.assertEqual(patch.status, 'quarantined')
        self.assertIn('undeclared-effect:', patch.reasons[0])

    def test_capability_inference(self):
        for proof, required in [('witness(w)', ('witnesses',)), ('log_ref(#e)', ('events',)),
                                ('backing(b)', ('backing',)), ('material(m)', ())]:
            body = 'propose 1 by tom as q promote q when evidence with ' + proof
            for src in (body, f'on bell {{ {body} }}', f'proc unused() {{ {body} }}',
                        f'amend p layer L2 by tom origin user {{ {body} }}',
                        f'amend p layer L1 by tom origin user with {proof} {{}}'):
                self.assertEqual(c.required_capabilities(src), required)
            self.assertEqual(c.required_capabilities('import m', {'m': f'module m proc f() {{ {body} }}'}),
                             required)
        self.assertEqual(c.required_capabilities('author {}'), ('generation',))
        self.assertEqual(c.required_capabilities('proc f() effects { author } {}'), ())

    def test_requires(self):
        self.assertEqual(c.required_capabilities('requires witnesses ' + CLAIM), ('witnesses',))
        for src, code in [('requires events ' + CLAIM, 'undeclared-capability: witnesses'),
                          ('requires world', 'unknown-capability: world'),
                          ('requires events, events', 'repeated-capability: events'),
                          ('requires events requires backing', 'repeated-requires:'),
                          ('if true { requires events }', 'only allowed at top level')]:
            with self.assertRaisesRegex(c.TypeError, code):
                c.run(src, grants=set())
        with self.assertRaisesRegex(c.TypeError, 'module-statement:'):
            c.typecheck('import m', {'m': 'module m requires events'})
        with self.assertRaisesRegex(c.TypeError, 'undeclared-effect:'):
            c.typecheck('import m', {'m': 'module m proc f() effects {} { let x = rng(3) }'})

    def test_grants_and_atomicity(self):
        world = c.run('log "start"', grants=set())
        before = p.serialize_world(world)
        for prefix, line in [('', None), ('\nrequires witnesses, events ', 2)]:
            with self.assertRaises(c.CapabilityError) as caught:
                c.resume(world, prefix + ' log "change" ' + CLAIM, grants=[])
            self.assertIsInstance(caught.exception, c.ProgramError)
            names = 'events, witnesses' if prefix else 'witnesses'
            self.assertEqual(str(caught.exception), 'missing-capability: ' + names)
            self.assertEqual(caught.exception.line, line)
            self.assertEqual(before, p.serialize_world(world))
        with self.assertRaisesRegex(c.ProgramError, 'unknown-capability: typo'):
            c.run('', grants={'typo'})
        with self.assertRaisesRegex(c.CapabilityError, 'missing-capability: events'):
            c.run('requires events', grants=set())
        result = apply_live_patch('', 'amend p layer L1 by tom origin user with witness(w) {}',
                                  grants=set())
        self.assertEqual(result.reasons, ['missing-capability: witnesses'])

    def test_usage_and_replay(self):
        src = 'requires witnesses, generation author { narrate "hi" } ' + CLAIM
        grants = ('generation', 'witnesses')
        expected = c.run(src, witnesses=PROOFS)
        world = c.run(src, witnesses=PROOFS, grants=iter(grants))
        self.assertEqual(world.usage, expected.usage)
        self.assertEqual((world.usage['author'], world.usage['evidence']), (1, 2))
        saved = p.serialize_world(world)
        self.assertNotIn('requires', saved)
        self.assertNotIn('grants', saved)
        self.assertEqual(p.world_hash(p.deserialize_world(saved)), p.world_hash(world))
        recorded, log = p.run_with_replay(src, witnesses=PROOFS, grants=grants)
        self.assertEqual(log['segments'][0]['grants'], ['generation', 'witnesses'])
        self.assertEqual(world, recorded)
        self.assertEqual(world, p.replay_world(log))
        p.resume_with_replay(recorded, log, 'requires events log "next"', grants={'events'})
        self.assertEqual(log['segments'][1]['grants'], ['events'])
        self.assertEqual(recorded, p.replay_world(log))

    def test_addresses(self):
        def digest(annotation):
            return c.definition_hashes(f'proc f() {annotation} {{ log "ok" }}')['proc', 'f']
        for annotation in ('', 'effects {}', 'effects { rng, forge }'):
            canonical = {'': '', 'effects {}': 'effects { } ',
                         'effects { rng, forge }': 'effects { forge, rng } '}[annotation]
            form = 'proc f() ' + canonical + '{ log "ok" }'
            self.assertEqual(digest(annotation), hashlib.sha256(form.encode()).hexdigest())
        self.assertEqual(digest('effects { rng, forge }'), digest('effects { forge, rng }'))
        self.assertNotEqual(digest('effects {}'), digest('effects { rng }'))

    def test_formatter(self):
        src = 'requires witnesses\nproc f()effects{promote,propose}{' + CLAIM + '}\ncall f()'
        formatted = format_source(src)
        self.assertEqual(formatted, format_source(formatted))
        for source in (src, formatted):
            self.assertIn('q', c.run(source, grants={'witnesses'}, witnesses=PROOFS).facts)
            with self.assertRaisesRegex(c.TypeError, 'undeclared-effect:'):
                c.typecheck(source.replace('promote,', ''))


if __name__ == '__main__':
    unittest.main()
