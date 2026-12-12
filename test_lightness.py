"""U7. Golden resource counts through the public interpreter."""
from pathlib import Path
import unittest
from unittest.mock import patch

import cardinal as c
import persistence
import run_scenarios


class Lightness(unittest.TestCase):
    def usage(self, source, steps, author=0, evidence=0):
        world = c.run(source)
        self.assertEqual(world.usage, dict(steps=steps, author=author, evidence=evidence))
        return world

    def test_deep_expression_diagnostic(self):
        with self.assertRaisesRegex(c.ProgramError, "expression too deeply nested") as caught:
            c.run("let ok=0\nlet x=" + "+".join(["1"] * 5002))
        self.assertEqual((caught.exception.line, caught.exception.column), (2, 1))

    def test_edb_reuse_preserves_observation_charges(self):
        source = ('setup {hold a ore x1} rule d "" {d(m) :- stock(_,m,_)} '
                  'let xs=listof d log "ok" let ys=listof d '
                  'discard ore x1 by a propose listof d by gm as q')
        with patch.object(c, "_base_relations", wraps=c._base_relations) as build:
            world = self.usage(source, 11)
        self.assertEqual(build.call_count, 2)
        self.assertEqual(world.proposals["q"].value, [])

    def test_worker_snapshot_shared_within_statement(self):
        source = ("type pair=Pair(a:list[int],b:list[int]) func inc(x:int):int=x+1 "
                  "let xs=Pair(a:map([1,2],inc),b:map([3,4],inc))")
        with patch.object(c._WorkerSnapshot, "capture", wraps=c._WorkerSnapshot.capture) as capture:
            world = c.run(source, parallel=True, workers=4)
        self.assertEqual(world.usage, dict(steps=7, author=0, evidence=0))
        self.assertEqual(capture.call_count, 1)

    def test_cost_table(self):
        for source, steps in [
            ("version 10.0 limits {steps:10} on done {}", 0),
            ("setup {hold a ore x2 hold b ore x1} let n=count(a,ore)", 2),
            ("func inc(x:int):int=x+1 let n=inc(1)", 3),
            ("let n=match true { true => 1, false => 0 }", 2),
            ("let xs=[1,2,3] let n=-(xs[1]+len(xs))*2", 2),
            ('let s="a"+"b" let same=[1,2]==[1,2]', 4),
            ("let xs=[1,2] let ys=xs+xs let zs=ys+xs", 13),
            ("let xs=[]+[1] let ys=xs+[]", 4),
            ("let xs=[rng(1),2]", 2),
            ("proc f(x:int){let y=x} call f(sum([1,2]))", 5),
            ('on done {log "ok"} tick {emit done}', 3),
            ('propose 1 by a as q let s=status of q let o=origin of q', 3),
            ('setup {hold a ore x1} rule has "items" {has(m) :- stock(_,m,_)} '
             'tick {if has("ore") {let xs=listof has}}', 7),
        ]:
            with self.subTest(source=source):
                self.usage(source, steps)
        self.usage('author {narrate "hi" invent "ore" by a as q}', 3, author=2)
        self.usage('propose 1 by a as q promote q when evidence >= 2 '
                   'with witness(al), witness(bo)', 2, evidence=2)

    def test_combinator_costs(self):
        # g contributes one nested application per element, in addition to f's entry.
        for size in (0, 1, 4):
            xs = str(list(range(size)))
            for expr, decl in [
                (f'map({xs},f)', 'func f(x:int):int=g(x)'),
                (f'filter({xs},f)', 'func f(x:int):bool=g(x)>0'),
                (f'fold({xs},0,f)', 'func f(a:int,x:int):int=a+g(x)'),
            ]:
                with self.subTest(expr=expr):
                    self.usage(f'func g(x:int):int=x+1 {decl} let y={expr}', 3 + 2 * size)
            self.usage(f'let y=sum({xs})', 1 + size)
            if size:
                self.usage(f'let y=max({xs})', 1 + size)

    def test_condition_map_and_limit_position(self):
        decl = 'func d(x:int):int=x+1\n'
        expr = f'len(map({list(range(500))},d)) > 0'
        for stmt in (f'let y={expr}', f'if {expr} {{}}'):
            self.usage(decl + stmt, 502)
            with self.assertRaises(c.LimitError) as caught:
                c.run(decl + stmt, limits={'steps': 10})
            self.assertEqual(caught.exception.line, 2)
        for stmt in ('if f()>0 {}', 'repeat f() {}'):
            with self.assertRaises(c.LimitError) as caught:
                c.run('func f():int=sum([1,2,3])\n  ' + stmt, limits={'steps': 3})
            self.assertEqual((caught.exception.line, caught.exception.column), (2, 3))

    def test_condition_paths(self):
        self.usage('if false and sum([1,2])>0 {} if true or rng(0)>0 {}', 2)
        self.usage('repeat sum([1,2]) {let x=1}', 8)
        self.usage('func f():int=match true {true => len([1]+[2]), false => 0} if f()>0 {}', 6)

    def test_rejected_join_and_cached_queries(self):
        for n in (1, 3, 5):
            holds = ' '.join(f'hold a m{i} x1' for i in range(n))
            source = (f'setup {{{holds}}} func reject(x:int):bool=sum([x,x])<0 '
                      'rule d "" {d(m) :- stock(_,m,_), stock(_,_,x), '
                      'not stock(_,m,0), reject(x)} ')
            for queries in (1, 3):
                body = ' '.join(f'propose listof d by gm as q{i}' for i in range(queries))
                world = self.usage(source + 'tick {' + body + '}',
                                   4 + queries + n + n*n + 3*n*n)
                self.assertEqual(world.proposals[f'q{queries-1}'].value, [])

    def test_declared_join_order(self):
        for atoms, prefixes in [('stock(h,_,_), stock(h,"ore",_)', 4),
                                ('stock(h,"ore",_), stock(h,_,_)', 3)]:
            source = ('setup {hold a ore x1 hold a salt x1} '
                      f'rule d "" {{d(h) :- {atoms}}} let xs=listof d')
            self.usage(source, 3 + prefixes + 1)

    def test_parallel_derived_commit(self):
        source = ('\n'
                  'func ok(x:int):bool=sum([x])>0\n'
                  'rule d "" {d(m) :- stock(_,m,_)}\n'
                  'rule e "" {e(m) :- d(m), ok(1)}\n'
                  '  propose listof e by gm as q')
        for limit in (12, 17):
            expected = None
            for workers in (None, 1, 2, 4):
                with self.subTest(limit=limit, workers=workers):
                    world = c.run("setup {hold a ore x1 hold b salt x1}" + source.split("  propose")[0])
                    options = dict(parallel=workers is not None, workers=workers,
                                   limits={'steps': limit + 3})
                    if limit == 12:
                        # Round one has produced d. Round two exceeds the budget
                        # on its second d(m) binding (after the first guard).
                        snapshots = []
                        build = c._base_relations

                        def capture(*args):
                            rows = build(*args)
                            snapshots.append(rows)
                            return rows

                        with patch.object(c, '_base_relations', capture), self.assertRaises(c.LimitError) as err:
                            c.resume(world, source, **options)
                        self.assertEqual((err.exception.line, err.exception.column), (5, 3))
                        self.assertEqual([(r['d'], r['e']) for r in snapshots], [({}, {})])
                    else:
                        c.resume(world, source, **options)
                        self.assertEqual(world.proposals['q'].value, ['ore', 'salt'])
                    self.assertEqual(world.usage["steps"], 4 if limit == 12 else 20)
                    measured = err.exception.attempted_usage if limit == 12 else world.usage
                    self.assertEqual(measured, dict(steps=min(limit+1, 17) + 3, author=0, evidence=0))
                    result = (persistence.serialize_world(world).encode(), world.log, world.errors, world.usage)
                    if workers is None:
                        expected = result
                    self.assertEqual(result, expected)

    def test_reference_scenario_usage(self):
        # Each triple is (steps, author, evidence) for one returned world.
        # branch_quest and modules_split each run two reference programs.
        expected = {
            'aggregation': [(12, 0, 2)], 'collections': [(10, 0, 0)],
            'datatypes': [(6, 0, 2)], 'derived_rules': [(57, 0, 0)],
            'parallel_determinism': [(28, 0, 0)], 'pip': [(3, 0, 2)],
            'goron': [(2, 0, 0)], 'quest': [(2, 0, 2)], 'stray': [(3, 0, 2)],
            'stray_pending': [(3, 0, 1)], 'self_evidence': [(3, 0, 2)],
            'repromote_quarantined': [(4, 0, 2)], 'material_actor': [(5, 0, 2)],
            'author_quest': [(4, 2, 2)], 'author_unbacked': [(3, 1, 2)],
            'view_borrow': [(4, 0, 0)], 'rng_draws': [(6, 0, 0)],
            'origin_chain': [(4, 1, 2)], 'branch_quest': [(3, 0, 2), (4, 0, 2)],
            'bindings': [(5, 0, 1)], 'procedures': [(15, 1, 4)],
            'modules_split': [(3, 0, 2), (6, 0, 2)], 'opposed_claims': [(4, 0, 4)],
            'retract_fact': [(3, 0, 4)], 'retract_insufficient': [(3, 0, 3)],
        }
        for name, counts in expected.items():
            observed = []

            def observe(*args, **kwargs):
                world = c.run(*args, **kwargs)
                observed.append(world.usage.copy())
                return world

            with self.subTest(name=name), patch.object(run_scenarios, 'run', observe):
                self.assertTrue(run_scenarios.check(name))
                self.assertEqual(observed, [dict(steps=s, author=a, evidence=e)
                                            for s, a, e in counts])

    def test_scenario_parallel_and_replay(self):
        source = (Path(__file__).parent / 'scenarios/lightness_costs.cardl').read_text()
        world, record = persistence.run_with_replay(source)
        saved = persistence.serialize_world(world)
        self.assertEqual(world.usage, dict(steps=20, author=0, evidence=0))
        copies = [persistence.replay_world(record), persistence.deserialize_world(saved)]
        copies.extend(c.run(source, parallel=True, workers=n) for n in (1, 2, 4))
        for copy in copies:
            self.assertEqual((copy.usage, copy.errors, copy.log),
                             (world.usage, world.errors, world.log))
            self.assertEqual(persistence.serialize_world(copy), saved)

    def test_amend_trial_budget(self):
        body = 'let xs=[rng(7)]+[rng(7)]'
        source = 'amend patch layer L2 by tom origin user with witness(milla) {' + body + '}'
        initial = dict(steps=1, author=0, evidence=1)
        predicted = c.World(usage=initial.copy())
        c.resume(predicted, body)
        self.assertEqual(predicted.usage, dict(steps=6, author=0, evidence=1))
        for limit in (5, 6):
            world = c.run(source, limits={'steps': limit}, witnesses={'milla': {"registrar": 'milla', 'about': ('patch',)}})
            patch = world.patches['patch']
            if limit == 5:
                self.assertEqual((patch.status, patch.reasons, world.usage, world.rng_log),
                                 ('quarantined', ['limit-exceeded: steps exceeded 5'], dict(initial, steps=6), []))
            else:
                self.assertEqual((patch.status, world.usage, world.rng_log),
                                 ('promoted', predicted.usage, predicted.rng_log))

    def test_rng_draws_and_previews(self):
        for tick in (False, True):
            def program(body):
                return 'tick {' + body + '}' if tick else body

            for k in (0, 1, 3):
                draws = ','.join(['rng(42)'] * k)
                world = self.usage(program(f'let xs=[{draws}]'), 1 + k + int(tick))
                self.assertEqual([d['draw'] for d in world.rng_log], list(range(1, k + 1)))
            for prefix, cost in [('', 0), ('let x=rng(42) ', 2)]:
                baseline = self.usage(program(prefix), cost + int(tick))
                preview = self.usage(program(prefix + 'if rng(42)>=0 {} repeat rng(42)%1 {}'),
                                     cost + 3 + int(tick))
                self.assertEqual(preview.rng_log, baseline.rng_log)
                self.assertEqual(preview.rng_state, baseline.rng_state)


if __name__ == '__main__':
    unittest.main()
