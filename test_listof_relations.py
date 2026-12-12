"""W1 fixed examples for relation reads."""
import unittest

import cardinal as c
import persistence as p


CLOSURE = """
worth a = 1 worth b = 1 worth c = 1 recipe first consumes b produces c
recipe second consumes a produces b
rule edge "" { edge(a,b) :- consumes(r,a,_), produces(r,b,_) }
rule reach "" { reach(a,b) :- edge(a,b) reach(a,b) :- reach(a,c), edge(c,b) }
propose listof reach by gm as rows
"""
STOCK = 'setup { hold umi fish x2 hold aki rice x10 } '
STOCK_ROWS = STOCK + 'propose listof stock by gm as rows'


class RelationLists(unittest.TestCase):
    def test_reachability(self):
        self.assertEqual(c.run(CLOSURE).proposals["rows"].value,
                         ['["a", "b"]', '["a", "c"]', '["b", "c"]'])

    def test_stock(self):
        self.assertEqual(c.run(STOCK_ROWS).proposals["rows"].value,
                         ['["aki", "rice", 10]', '["umi", "fish", 2]'])

    def test_unary_preserves_values(self):
        source = STOCK + 'rule qty "" { qty(n) :- stock(_,_,n) } propose listof qty by gm as rows'
        self.assertEqual(c.run(source).proposals["rows"].value, [10, 2])

    def test_unknown_at_author_time(self):
        with self.assertRaisesRegex(c.TypeError, "unknown-relation: missing"):
            c.typecheck("let xs=listof missing")

    def test_deterministic_order(self):
        self.assertEqual(c.run(CLOSURE).proposals["rows"].value,
                         c.run(CLOSURE).proposals["rows"].value)

    def test_snapshot_round_trip(self):
        world = c.run(STOCK_ROWS)
        restored = p.deserialize_world(p.serialize_world(world))
        self.assertEqual(restored.proposals["rows"].value, world.proposals["rows"].value)
