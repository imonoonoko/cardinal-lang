"""U5 derived relations, including snapshot, accounting and declaration boundaries."""
import hashlib
import json
from pathlib import Path
import unittest

import cardinal as c
import persistence as p


SCENARIO = (Path(__file__).parent / "scenarios/derived_rules.cardl").read_text()
RULE = 'rule d "desc" { d(n) :- stock(_, _, n) }'
STOCK = 'setup { hold a x x2 hold b x x10 hold c x x2 } '
WITNESSES = {w: {"about": ["edit", "q"]} for w in ("ann", "bob")}
PROMOTE = 'promote q when evidence >= 2 with witness(ann), witness(bob)'
PATCH = 'amend edit layer L1 by gm origin user with witness(ann), witness(bob) { '


def patch_witnesses(body):
    binding = {"about": ["edit"], "expression": "{ " + body + " }"}
    return dict.fromkeys(WITNESSES, binding)


class Derived(unittest.TestCase):
    def test_closure(self):
        world = c.run(SCENARIO + ' propose needs("blade","metal") by smith as middle')
        self.assertTrue(world.proposals["middle"].value)
        self.assertEqual(world.proposals["before"].value, ["ore"])
        self.assertEqual(world.proposals["after"].value, ["metal"])

    def test_constructor_facts(self):
        src = ('type task = Deliver(place:str, items:list[int]) | Done '
               'rule destinations "" { destinations(p) :- Deliver(p, _) } '
               'propose Deliver(items:[2],place:"mill") by gm as q ' + PROMOTE +
               ' propose listof destinations by gm as destinationsFound '
               'propose Deliver("mill",[2]) by gm as contains '
               'propose listof fact by gm as texts')
        world = c.run(src, witnesses=WITNESSES)
        self.assertEqual(world.proposals["destinationsFound"].value, ["mill"])
        self.assertIs(world.proposals["contains"].value, True)
        self.assertEqual(world.proposals["texts"].value, [world.facts["q"]])

    def test_proposal_relation(self):
        src = ('rule actors "" { actors(a) :- proposal(_,a,"proposed") } '
               'propose 1 by gm as q propose listof actors by gm as ps')
        self.assertEqual(c.run(src).proposals["ps"].value, ["gm"])

    def test_strata(self):
        src = STOCK + RULE + (' rule missing "" { missing(n) :- d(n), not small(n) } '
                              'rule small "" { small(n) :- d(n), n < 5 } '
                              'propose listof missing by gm as q')
        self.assertEqual(c.run(src).proposals["q"].value, [10])

    def test_invalid(self):
        errors = [
            ('rule d "" { d(x) :- fact(x), not d(x) }', 'unstratified-rule: d'),
            ('rule a "" { a(x) :- fact(x), not b(x) } rule b "" { b(x) :- a(x) }', 'unstratified-rule: a'),
            ('rule d "" { d(x) :- fact(y) }', 'unsafe-rule: x'),
            ('rule d "" { d(x) :- fact(x), not fact(y) }', 'unsafe-rule: y'),
            ('rule d "" { d(x) :- fact(x), x == y }', 'unsafe-rule: y'),
            ('rule d "" { d(x) :- other(x) }', 'unknown-relation: other'),
            ('rule d "" { bad(x) :- fact(x) }', 'rule-arity: bad'),
            ('rule d "" { d(x) :- fact(x) d(x,x) :- fact(x) }', 'rule-arity: d'),
            ('rule d "" { d(x) :- fact(x,x) }', 'rule-arity: fact'),
            ('let x=listof stock', 'rule-arity: stock'),
            ('let x=listof missing', 'unknown-relation: missing'),
            ('rule stock "" { stock(x) :- fact(x) }', 'reserved-relation: stock'),
            ('rule d "" { d(x) :- fact(x), rng(3) > 0 }', 'impure-rule: rng'),
            ('rule d "" { d(x) :- fact(x), count(a,b) == 0 }', 'impure-rule: count'),
            ('let x=fact(1)', 'type-mismatch:'),
            ('type t=A let x=A()', 'rule-arity: A'),
            ('rule d "" { d(x) :- fact(x), stock(_,_,x) }', 'type-mismatch:'),
            ('rule d "" { d(x) :- fact(x) d(x) :- stock(_,_,x) }', 'type-mismatch:'),
            ('rule d "" { d(x) :- fact(x), x }', 'type-mismatch:'),
        ]
        for src, error in errors:
            with self.subTest(src=src), self.assertRaisesRegex(c.TypeError, error):
                c.typecheck(src)
        with self.assertRaises(c.ProgramError):
            c.typecheck('rule d "" {}')

    def test_sorted_and_composed(self):
        src = STOCK + RULE + (' func positive(x:int):bool=x>0 '
                              'propose filter(listof d,positive) by gm as q '
                              'propose len(listof d) by gm as n')
        for _ in range(2):
            world = c.run(src)
            self.assertEqual(world.proposals["q"].value, [10, 2])
            self.assertEqual(world.proposals["n"].value, 2)

    def test_lazy_first_query_inside_nested_tick(self):
        src = ('propose 7 by gm as q tick { ' + PROMOTE +
               ' tick { propose fact("7") by gm as first } } '
               'tick { propose fact("7") by gm as second }')
        world = c.run(src, witnesses=WITNESSES)
        self.assertIs(world.proposals["first"].value, False)
        self.assertIs(world.proposals["second"].value, True)
        world = c.run('propose 7 by gm as q ' + PROMOTE + ' propose fact("7") by gm as yes',
                      witnesses=WITNESSES)
        self.assertIs(world.proposals["yes"].value, True)

    def test_persistence(self):
        world, log = p.run_with_replay(SCENARIO)
        self.assertEqual(world.facts, {})
        saved = p.serialize_world(world)
        doc = json.loads(saved)
        self.assertEqual(doc["version"], 1)
        self.assertEqual(set(doc["world"]), set(json.loads(p.serialize_world(c.run("")))["world"]))
        restored = p.deserialize_world(saved)
        self.assertEqual(p.world_hash(world), p.world_hash(restored))
        self.assertEqual(p.world_hash(world), p.world_hash(p.replay_world(log)))
        c.resume(restored, 'propose stock("smith","metal",1) by smith as resumed')
        self.assertIs(restored.proposals["resumed"].value, True)

    def test_steps(self):
        src = STOCK + RULE + ' tick { if d(2) { let xs=listof d } }'
        # setup, declaration, tick, if, let, plus three stock matches and two distinct tuples
        self.assertEqual(c.run(src).usage["steps"], 10)
        with self.assertRaises(c.LimitError) as caught:
            c.run(src.replace('if d', '\nif d'), limits={"steps": 5})
        self.assertEqual(caught.exception.line, 2)
        many = 'setup { ' + ' '.join(f'hold a m{i} x1' for i in range(25)) + ' } '
        with self.assertRaises(c.LimitError):
            c.run(many + 'rule pair "" { pair(x,y) :- stock(_,x,_),stock(_,y,_) } let q=pair("a","b")',
                  limits={"steps": 100})

    def test_hashes_and_amend(self):
        old = 'rule d "desc"'
        changed = RULE.replace('stock(_, _, n)', 'stock(_, _, n), n < 3')
        digest = lambda s: hashlib.sha256(s.encode()).hexdigest()
        self.assertEqual(c.definition_hashes(old)["rule", "d"], digest(old))
        self.assertEqual(c.definition_hashes(RULE)["rule", "d"], digest(RULE))
        self.assertEqual(c.definition_hashes(RULE), c.definition_hashes(RULE.replace(' ', '\n')))
        world = c.run(STOCK + RULE + ' ' + PATCH + changed + ' } propose listof d by gm as q',
                      witnesses=patch_witnesses(changed.replace('n < 3', '(n < 3)')))
        patch = world.patches["edit"]
        self.assertEqual(patch.status, "promoted", patch.reasons)
        self.assertEqual(patch.definition_changes, (dict(kind="rule", name="d", before=digest(RULE),
                                                        after=c.definition_hashes(changed)["rule", "d"]),))
        self.assertEqual(world.proposals["q"].value, [2])

    def test_module(self):
        modules = {"m": 'module m rule hidden "" { hidden(n) :- stock(_,_,n) } '
                        'export rule shown "" { shown(n) :- hidden(n) }'}
        src = 'import m ' + STOCK + 'rule d "" { d(n) :- shown(n) } propose shown(2) and d(10) by gm as q'
        self.assertIs(c.run(src, modules=modules).proposals["q"].value, True)
        for query in ('let x=listof hidden', 'rule d "" { d(x) :- hidden(x) }'):
            with self.assertRaisesRegex(c.TypeError, "private-name: hidden"):
                c.typecheck('import m ' + query, modules)

    def test_recursive_component_and_negative_literal(self):
        src = ('rule a "" { a(x) :- b(x) } '
               'rule b "" { b(-2) :- true b(x) :- a(x) } '
               'rule seen "" { seen(true) :- b(-2), not b(0) } '
               'propose listof seen by gm as p')
        self.assertEqual(c.run(src).proposals["p"].value, [True])

    def test_guard_scope_and_errors(self):
        src = (STOCK + 'func large(x:int):bool=x>3 func ok(s:str):bool=s=="yes" '
               'rule d "" { d(x) :- stock(_,_,x), large(x), ok("yes") } '
               'propose listof d by gm as q')
        self.assertEqual(c.run(src).proposals["q"].value, [10])
        with self.assertRaisesRegex(c.ProgramError, "list-index:"):
            c.run(STOCK + 'rule d "" { d(x) :- stock(_,_,x), [0][x] == 0 } let xs=listof d')
        with self.assertRaisesRegex(c.TypeError, "unsafe-rule: y"):
            c.typecheck('let y=1 rule d "" { d(x) :- stock(_,_,x), x==y }')

    def test_handler_snapshots(self):
        src = ('on first { propose 1 by gm as q '
               'propose proposal("1","gm","proposed") by gm as inside } '
               'on second { propose proposal("1","gm","proposed") by gm as later } '
               'tick { emit first emit second }')
        world = c.run(src)
        self.assertIs(world.proposals["inside"].value, False)
        self.assertIs(world.proposals["later"].value, True)

    def test_trial_isolation(self):
        src = (STOCK + RULE + ' ' + PATCH +
               'rule d "candidate" { d(x) :- stock(_,_,x), not e(x) } } '
               'rule e "" { e(x) :- d(x) } propose listof d by gm as q')
        world = c.run(src, witnesses=patch_witnesses('rule d "candidate" { d(x) :- stock(_, _, x), not e(x) }'))
        self.assertEqual(world.patches["edit"].status, "quarantined")
        self.assertIn("unstratified-rule:", world.patches["edit"].reasons[0])
        self.assertEqual(world.proposals["q"].value, [10, 2])
        src = STOCK + RULE + ' ' + PATCH + 'let xs=listof d }'
        world = c.run(src, witnesses=patch_witnesses('let xs = listof d'), limits={"steps": 4})
        self.assertEqual(world.patches["edit"].status, "quarantined")
        self.assertIn("limit-exceeded:", world.patches["edit"].reasons[0])
        self.assertEqual(world.usage["steps"], 3)

    def test_nested_program_declaration(self):
        src = STOCK + 'if true { if true { ' + RULE + ' } } propose listof d by gm as q'
        self.assertEqual(c.run(src).proposals["q"].value, [10, 2])

    def test_rule_targets(self):
        for decl in (RULE, 'rule d "desc"'):
            world = c.run(decl + ' let listof = 3 propose listof by gm as n propose d by gm as q')
            self.assertEqual(world.proposals["q"].value, "d")
            self.assertEqual(world.proposals["n"].value, 3)


if __name__ == "__main__":
    unittest.main()
