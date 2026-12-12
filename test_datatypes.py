"""U4 nominal values, pattern coverage and structured evidence."""
import hashlib
import json
import unittest
from pathlib import Path

import cardinal as c
import persistence as p
from formatter import format_source
from repl import ReplSession, split_statements


TREE = 'type tree = Leaf(n: int) | Pair(left: tree, right: tree)'
POINT = 'type point = Point(x: int, y: int)'
QUEST = 'type quest = Deliver(place: point, cargo: list[str]) | Cancel'
TASK = 'Deliver(cargo: ["ore"], place: Point(y: 4, x: 2))'
PROMOTE = 'promote q when evidence >= 2 with witness(ann), witness(bob)'


def evidence(target, **binding):
    return {w: dict(registrar=w, about=[target], **binding) for w in ("ann", "bob")}


class Datatypes(unittest.TestCase):
    def value(self, declarations, expr):
        return c.run(f'{declarations}\npropose {expr} by tom as q').proposals['q'].value

    def test_records_sums_and_lists(self):
        defs = POINT + '''
type result = Ok(p: point) | Error(p: point, msg: str)
func keep(p:point):bool = p.x > 0
func wrap(p:point):result = Ok(p:p)
proc submit(items:list[result]) { propose items by tom as q }
let p = Point(y:4, x:2)
let xs = filter([p] + [Point(x:0,y:0)], keep)
call submit(map(xs,wrap))
'''
        self.assertEqual(c.run(defs).proposals['q'].value[0].get('p').get('x'), 2)
        self.assertTrue(self.value(POINT, '[Point(y:4,x:2)] == [Point(x:2,y:4)]'))
        self.assertEqual(self.value(defs.replace('call submit(map(xs,wrap))',''), 'wrap(xs[0]).p.y'), 4)

    def test_match_patterns_and_scope(self):
        defs = TREE + ' let n = 9 let v = Pair(right:Leaf(n:3), left:Leaf(n:2))'
        expr = 'match v { Pair(Leaf(n), _) => n, Pair(_, _) => 0, Leaf(_) => 1 } + n'
        self.assertEqual(self.value(defs, expr), 11)
        for expr, result in [('match -1 { -1 => 2, n => n }', 2),
                             ('match "ore" { "ice" => "", x => x }', 'ore'),
                             ('match true { false => [2], true => [] }', []),
                             ('match [1] { xs => xs[0] }', 1)]:
            with self.subTest(expr=expr):
                self.assertEqual(self.value('', expr), result)

    def test_coverage_and_type_errors(self):
        for source, code in [
            (TREE + ' let v = match Leaf(n:1) { Leaf(_) => 1, Pair(Leaf(_), _) => 2 }',
             'non-exhaustive-match: Pair'),
            ('let v = match 2 { 2 => 0 }', 'non-exhaustive-match: int'),
            ('let v = match true { false => 1, false => 2 }', 'redundant-arm: 2'),
            (TREE + ' let v = match Leaf(n:1) { Pair(x,x) => x, _ => Leaf(n:1) }', 'repeated-binding:'),
            ('let v = match 1 { true => 2, _ => 2 }', 'type-mismatch:'),
            ('let v = match true { true => 1, false => false }', 'type-mismatch:'),
            ('let v = match 1 { Foo(_) => 2, _ => 2 }', 'unknown-constructor:'),
            (TREE + ' let v = match Leaf(n:1) { Pair(_) => 0, _ => 1 }', 'constructor-arity:'),
            ('let v = Z(n:1)', 'unknown-constructor:'),
            ('opposes Z(n:1), 2', 'unknown-constructor:'),
            (POINT + ' let v = Point(z:0)', 'unknown-field:'),
            (POINT + ' let v = Point(x:0)', 'missing-field:'),
            (POINT + ' let v = Point(x:0,x:1)', 'repeated-field:'),
            (POINT + ' let v = Point', 'constructor-arity:'),
            (POINT + ' let v = Point(x:false,y:0)', 'type-mismatch:'),
            ('type s = A type s = B', 'repeated-type:'),
            ('type int = A', 'repeated-type:'),
            ('type s = A type t = A', 'repeated-constructor:'),
            ('func A():int=1 type t=A', 'repeated-constructor:'),
            ('type t=A proc A() {}', 'repeated proc'),
            ('type s = A(x:int,x:int)', 'repeated-field:'),
            ('type s = A(x:list[missing])', 'unknown-type:'),
            ('func f():missing=2', 'unknown-type:'),
            (TREE + ' let v = Leaf(n:1).n', 'unknown-field:'),
            ('type s=A(n:int)|B(n:str) let v=A(n:1).n', 'unknown-field:'),
            ('let v = [1].x', 'unknown-field:'),
            ('type t=A let v=A < A', 'type-mismatch:'),
            ('type t=A type s=B let v=A == B', 'type-mismatch:'),
            ('func f():int=match true {true => 1, false => rng(2)}', 'impure-func:'),
            ('if match 1 { _ => true } {}', 'condition-match:'),
            ('repeat match 1 { _ => 2 } {}', 'condition-match:'),
        ]:
            with self.subTest(source=source), self.assertRaisesRegex(c.TypeError, code) as caught:
                c.typecheck(source)
            self.assertIsNotNone(caught.exception.column)

    def test_context_keywords_and_arity(self):
        self.assertEqual(self.value('let match = 3 let type = match', 'match + type'), 6)
        self.assertEqual(self.value('', 'match("ore")'), 'match("ore")')
        c.typecheck('let match = [true] if match[0] {}')
        for source in ['type t=A()', 'type t=A(x:int,)', POINT + ' let a=Point(x:1,y:2,)',
                       'let a=match true { _ => 1, }']:
            with self.subTest(source=source), self.assertRaises(c.ProgramError):
                c.typecheck(source)

    def test_claim_bindings(self):
        defs = QUEST + ' ' + POINT + ' let task = ' + TASK
        for expr, claim, status in [
            ('task', {'ctor':'Deliver'}, 'quarantined'),
            ('task', {'ctor':'Deliver','fields':{'cargo':['ore']}}, 'quarantined'),
            ('task', {'ctor':'Deliver','fields':{'place':{'ctor':'Point','fields':{'x':2}}}}, 'quarantined'),
            ('task', {'ctor':'Deliver','fields':{'cargo':['wood']}}, 'quarantined'),
            ('task', {'ctor':'Cancel'}, 'quarantined'),
            ('"task"', {'ctor':'Deliver'}, 'quarantined'),
        ]:
            with self.subTest(expr=expr, claim=claim):
                world = c.run(f'{defs} propose {expr} by tom as q {PROMOTE}',
                              witnesses=evidence('q', expression=expr, claim=claim))
                self.assertEqual(world.proposals['q'].status, status)
                if world.errors:
                    self.assertEqual(world.errors[0].code, 'unbound-evidence:')
                    self.assertIn('claim-mismatch', world.errors[0].detail)
        world = c.run(f'{defs} propose task by tom as q {PROMOTE}',
                      witnesses=evidence('q', expression='Cancel', claim={'ctor':'Deliver'}))
        self.assertIn('expression-mismatch', world.errors[0].detail)
        for invalid in [None, {}, {'ctor':3}, {'ctor':'X','fields':[]},
                        {'ctor':'X','fields':{'v':[{}]}}]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                c.run('', witnesses=evidence('q', claim=invalid))

    def test_invent_and_opposition(self):
        source = (POINT + ' type t = NoneHere opposes Point(y:4,x:2), NoneHere '
                  'author { invent Point(x:2,y:4) by tom as q } ' + PROMOTE +
                  ' propose NoneHere by tom as other ' + PROMOTE.replace('promote q','promote other'))
        witnesses = evidence('q', claim={'ctor':'Point', 'fields':{'x':2,'y':4}})
        self.assertEqual(c.run(source, witnesses=witnesses).proposals['q'].status, 'promoted')
        witnesses = {w: {"registrar": w, 'about':['q','other']} for w in ('ann','bob')}
        world = c.run(source.replace('author { invent','propose').replace('as q }','as q'), witnesses=witnesses)
        self.assertEqual(world.errors[0].code, 'contradiction:')

    def test_world_and_replay(self):
        source = f'{QUEST} {POINT} propose {TASK} by tom as q {PROMOTE} propose [{TASK}] by tom as pending'
        world, log = p.run_with_replay(source, witnesses=evidence('q', claim={'ctor':'Deliver','fields':{'cargo':['ore'],'place':{'ctor':'Point','fields':{'x':2,'y':4}}}}))
        self.assertEqual(world.facts['q'], 'Deliver(place: Point(x: 2, y: 4), cargo: ["ore"])')
        saved = p.serialize_world(world)
        self.assertEqual(p.world_hash(p.deserialize_world(saved)), p.world_hash(world))
        replay = p.deserialize_replay_log(p.serialize_replay_log(log))
        self.assertEqual(p.world_hash(p.replay_world(replay)), p.world_hash(world))
        doc = json.loads(saved)
        wire = doc['world']['proposals']['q']['value']
        self.assertEqual((wire['type'], wire['adt'], wire['ctor']), ('adt','quest','Deliver'))
        wire['fields'].append(wire['fields'][0])
        with self.assertRaises(ValueError):
            p.deserialize_world(json.dumps(doc))

    def test_hashes_and_amend(self):
        base = 'type t = A'
        edit = 'type t = A | B'
        key = ('type', 't')
        before = c.definition_hashes(base)[key]
        after = c.definition_hashes(edit)[key]
        self.assertEqual(after, hashlib.sha256(edit.encode()).hexdigest())
        self.assertNotEqual(before, after)
        self.assertNotEqual(before, c.definition_hashes('type u = A')['type','u'])
        world = c.run(base + ' amend edit layer L1 by gm origin user with witness(ann), witness(bob) { '
                      + edit + ' }', witnesses=evidence('edit', expression='{ ' + edit + ' }'))
        self.assertEqual(world.patches['edit'].definition_changes,
                         (dict(kind='type', name='t', before=before, after=after),))

    def test_amend_preserves_match_coverage(self):
        prefix = ('type t = A func current():t = A '
                  'amend edit layer L1 by gm origin user with witness(ann), witness(bob) '
                  '{ type t = A | B func current():t = B } ')
        inputs = dict(witnesses=evidence('edit', expression='{ type t = A | B func current() : t = B }'))
        world = c.run(prefix + 'propose match current() { A => 1 } by gm as q', **inputs)
        self.assertEqual(world.patches['edit'].status, 'quarantined')
        self.assertIn('non-exhaustive-match: B', world.patches['edit'].reasons[0])
        self.assertEqual(world.proposals['q'].value, 1)
        world = c.run(prefix + 'propose match current() { _ => 2 } by gm as q', **inputs)
        self.assertEqual(world.patches['edit'].status, 'promoted')
        self.assertEqual(world.proposals['q'].value, 2)

    def test_visibility_and_placement(self):
        modules = {'lib':'module lib export type shown = Yes type hidden = Secret'}
        world = c.run('import lib(shown) propose Yes by tom as q', modules=modules)
        self.assertEqual(world.proposals['q'].value.name, 'shown')
        for source in ('let x=Secret','func f(x:hidden):int=1'):
            with self.assertRaisesRegex(c.TypeError,'private-name:'):
                c.typecheck('import lib ' + source, modules)
        c.typecheck('if false { type s = A } let x = A')
        for header in ('repeat 1', 'tick', 'on bell', 'view a m as n in', 'setup', 'author'):
            with self.subTest(header=header), self.assertRaises(c.ProgramError):
                c.typecheck(header + ' { type s = A }')

    def test_accounting_and_lazy_rng(self):
        source = 'propose match rng(1) { _ => match true { false => rng(2), true => 3 } } by tom as q'
        world = c.run(source)
        self.assertEqual(world.usage['steps'], 4)
        self.assertEqual([r['seed'] for r in world.rng_log], [1])
        with self.assertRaises(c.LimitError):
            c.run(source, limits={'steps':2})

    def test_formatter_and_repl(self):
        source = (Path(__file__).parent / 'scenarios/datatypes.cardl').read_text()
        formatted = format_source(source)
        self.assertEqual(format_source(formatted), formatted)
        session = ReplSession(witnesses={w: {"registrar": w, 'about':['quest'], 'claim':{'ctor':'Deliver','fields':{'item':'wheat','dest':'mill'}}}
                                        for w in ('milla','zoe')})
        for stmt in split_statements(formatted):
            session.feed(stmt)
        self.assertEqual(session.world.facts, {'quest':'task'})
        self.assertEqual(session.world.proposals['destination'].value, 'mill')


if __name__ == '__main__':
    unittest.main()
