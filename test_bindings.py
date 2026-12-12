"""N4 bindings through the public checker and interpreter."""
import re
import unittest

from cardinal import ProgramError, TypeError, run, typecheck


class BindingsTests(unittest.TestCase):
    def test_values_and_replay(self):
        source = '''worth ore = 1 worth bar = 1 recipe make-bar consumes ore produces bar setup { hold a ore x2 }
let material = "ore"
let n = count(a, material)
forge make-bar by a
let ready = n == 2
let label = "bar"
propose n + count(a, bar) by a as total
author { invent label + "!" by a as seed }
propose ready and true by a as flag
if ready { promote total when evidence >= n with material(bar), material(ore) }
'''
        world = run(source)
        self.assertEqual(world, run(source))
        self.assertEqual([e.code for e in world.errors], ["below-threshold:"])
        self.assertNotIn("total", world.facts)
        self.assertEqual(world.proposals["total"].value, 3)
        self.assertEqual(world.proposals["seed"].value, "bar!")
        self.assertIs(world.proposals["flag"].value, True)
        self.assertIn({"line": 3, "statement": "let n = count(a, material)"}, world.log)

    def test_nested_shadowing(self):
        world = run('''worth ore = 1 worth bar = 1 recipe make-bar consumes ore produces bar setup { hold a ore x3 }
let n = "outer"
tick {
    let n = 2
    view a ore as n in {
        let next = n + 1
        if next == 4 {
            let yes = true
            tick { if yes { propose next by a as nested } }
        }
    }
    propose n by a as middle
}
propose n by a as outside''')
        self.assertEqual([p.value for p in world.proposals.values()], [4, 2, "outer"])

    def test_invalid_names(self):
        for source, message in [
            ('propose 1 + x by a as p', 'undefined-name: x'),
            ('let x = x', 'undefined-name: x'),
            ('let x = 1\nlet x = 2', 'repeated-binding: x'),
            ('let x = 1\nrule x "rule"', 'repeated-binding: x'),
            ('propose 1 by a as x\nlet x = 1', 'repeated-binding: x'),
            ('view a ore as x in {\nlet x = 1 }', 'repeated-binding: x'),
            ('setup { let x = 1 }', 'setup accepts only hold declarations'),
            ('author { let x = 1 }', 'author block allows only author effects: let'),
            ('let x = 1 + "a"', 'type-mismatch:'),
        ]:
            with self.subTest(source=source):
                line = 2 if '\nlet' in source else 1
                with self.assertRaisesRegex(TypeError, f'^line {line}: ' + re.escape(message)):
                    typecheck(source)

    def test_escape(self):
        for block in ('if true', 'tick', 'view a ore as v in', 'amend p layer L2 by a origin user'):
            for use in ('if x {}', 'propose x by a as q', 'let y = x'):
                with self.subTest(block=block, use=use):
                    with self.assertRaisesRegex(TypeError, '^line 2: scope-escape: x$'):
                        typecheck(f'{block} {{ let x = true }}\n{use}')
        with self.assertRaisesRegex(TypeError, 'scope-escape: x'):
            typecheck('if true { let x = true } else { if x {} }')

    def test_amend_isolation(self):
        world = run('''let x = 9
amend good layer L2 by a origin user { let x = 4 propose x by a as inner }
amend bad layer L2 by a origin user { let y = x }
propose x by a as outer''')
        self.assertEqual(world.patches["good"].status, "promoted")
        self.assertEqual(world.patches["bad"].reasons, ["line 3: undefined-name: x"])
        self.assertEqual([p.value for p in world.proposals.values()], [4, 9])

    def test_assignment_is_rejected(self):
        for statement in ('x = 2', 'x += 2'):
            with self.subTest(statement=statement), self.assertRaises(ProgramError):
                typecheck('let x = 1\n' + statement)


if __name__ == '__main__':
    unittest.main()
