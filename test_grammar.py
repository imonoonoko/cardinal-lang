"""Conformance corpus for SPEC §2. Placement examples use satisfiable operands."""
import ast
import inspect
import re
import unittest
from pathlib import Path

import cardinal as c


SPEC = Path(__file__).parent / "docs" / "SPEC.md"
if not SPEC.exists():
    SPEC = Path(__file__).with_name("SPEC.md")
EXAMPLES = '''
version 10.0
limits { steps: 10 }
requires events
module fixture
import lib(item)
export rule exported "value"
world village
actor bob
rule law "law"
recipe trade consumes ore x2, tin produces bar
worth ore = 01
source ore budget 01
gate threshold 01
func double(value: int): int = value * 2
proc work(items: list[int], yes: bool, label: str) {}
setup { hold sam ore x 3 }
hold sam ore x3
opposes 1, 2
propose claim("work") by sam as q
invent claim("quest") by sam as fresh
promote q when evidence >= 1 with backing(ore), material(ore)
revive q when evidence with witness(tom)
retract q when evidence with log_ref(#event)
quarantine q because "review"
forge trade by sam
transfer ore x2 from sam to tom
discard ore x2 by sam
draw ore x2 from source by sam
enact q
log "ok"
narrate "hello"
author { narrate "story" }
tick 2 { log "tick" }
repeat 2 {}
emit bell
on bell {}
if true {} else if false {} else {}
view sam ore as stock in {}
let value = not false and (1 + 2 * 3 >= 5) or true
call helper()
amend change layer L1 by sam origin ai with witness(tom) {}
'''.strip().splitlines()

CONTEXTS = ('top', 'setup', 'author', 'tick', 'view', 'if', 'repeat',
            'on', 'proc', 'amend', 'module')


def placement(source, context):
    kind = source.split()[0]
    prefix = {
        'recipe': 'worth ore = 1 worth tin = 1 worth bar = 1',
        'forge': 'worth ore = 1 worth bar = 1 recipe trade consumes ore produces bar setup { hold sam ore x3 }',
        'transfer': 'setup { hold sam ore x3 }',
        'discard': 'setup { hold sam ore x3 }',
        'draw': 'source ore budget 3',
        'call': 'proc helper() {}',
    }.get(kind, '')
    if kind in ('promote', 'revive', 'retract', 'quarantine', 'enact'):
        prefix = 'propose claim("work") by sam as q'
        if kind == 'enact':
            prefix += ' promote q when evidence with witness(tom)'
    modules = {'lib': 'module lib export actor item'}
    if context == 'module':
        # Resolve this statement directly at module scope.
        modules['fixture'] = (prefix + ' ' if kind == 'recipe' else '') + source
        return c.typecheck('import fixture', modules)
    if context == 'proc':
        author = kind in ('invent', 'narrate')
        marker = 'author' if author else ''
        invocation = 'author { call wrapper() }' if author else 'call wrapper()'
        source = f'proc wrapper() {marker} {{ {source} }} {invocation}'
    elif context != 'top':
        header = {'view': 'view sam ore as stock in', 'if': 'if true',
                  'on': 'on handler', 'repeat': 'repeat 1',
                  'amend': 'amend patch layer L3 by sam origin user'}.get(context, context)
        if context == 'author' and kind == 'call':
            prefix = 'proc helper() author {}'
        source = f'{header} {{ {source} }}'
    return c.typecheck(prefix + ' ' + source, modules)


def parser_keywords():
    """Read match operands, including operator tuples and named alternatives."""
    words = set(c._INTRINSICS)
    tree = ast.parse(inspect.getsource(c.Parser))
    for node in ast.walk(tree):
        operands = []
        if isinstance(node, ast.Compare):
            operands = node.comparators
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr == 'word':
                operands = node.args
            elif node.func.attr == 'binary':
                operands = node.args[1:]
        for operand in operands:
            if isinstance(operand, ast.Name) and operand.id in ('_SCALARS', '_DECLARATIONS'):
                words.update(getattr(c, operand.id))
            for part in ast.walk(operand):
                if isinstance(part, ast.Constant) and isinstance(part.value, str):
                    if re.fullmatch(c.ID, part.value) and part.value not in ('IDENT', 'NUM', 'STRING', 'EOF'):
                        words.add(part.value)
    return words


class Grammar(unittest.TestCase):
    def test_keyword_table(self):
        section = SPEC.read_text().split('### 2.4 ')[1].split('## 3.')[0]
        cells = re.findall(r'^\| (.*?) \|', section, re.M)
        listed = {word for cell in cells for word in re.findall(r'`([\w-]+)`', cell)}
        self.assertEqual(listed, parser_keywords())

    def test_placement_and_productions(self):
        section = SPEC.read_text().split('### 2.3 ')[1].split('### 2.4 ')[0]
        rows = dict(re.findall(r'^\| `(\w+)` \| (.*?) \|$', section, re.M))
        self.assertEqual(set(rows), {s.split()[0] for s in EXAMPLES})
        for source in EXAMPLES:
            kind = source.split()[0]
            expected = rows[kind].split(' | ')
            self.assertEqual(len(expected), len(CONTEXTS))
            self.assertIn('○', expected)
            for context, mark in zip(CONTEXTS, expected):
                with self.subTest(source=source, context=context):
                    if mark == '○':
                        placement(source, context)
                    else:
                        self.assertEqual(mark, '×')
                        with self.assertRaises((c.ProgramError, c.TypeError)):
                            placement(source, context)

    def test_names_and_atoms(self):
        c.typecheck('setup { hold tick and x1 } actor tick actor promote actor true '
                    'actor my-actor actor line3 rule if "s" let count = 1 proc log() {}')
        c.typecheck('let and = 1 let or = and let result = or')
        for name in ('and', 'tick'):
            with self.assertRaisesRegex(c.TypeError, 'undefined-name:'):
                c.typecheck('let result = ' + name)
        for expr, tag in [('true', 'bool'), ('false', 'bool'), ('not true', 'un'),
                          ('len("s")', 'call'), ('count("s")', 'call'), ('len([])', 'len'),
                          ('rng(3)', 'rng'), ('count(sam,ore)', 'count'), ('[1][0][-1]', 'index')]:
            with self.subTest(expr=expr):
                self.assertEqual(c.Parser('let v = ' + expr).parse()[0].args[1][0], tag)
        c.typecheck('version 010.00 log "two\nlines" // comment\n tick {}')
        repeat, = c.typecheck('tick 2 {}')
        self.assertEqual((repeat.kind, repeat.args[1][0].kind), ('repeat', 'tick'))
        c.typecheck('amend patch layer L0 by sam origin user {}')

    def test_statement_inventory(self):
        kinds = set()
        for source in EXAMPLES:
            stmt, = c.Parser(source).parse()
            head = source.split()[0]
            self.assertEqual(stmt.exported, head == 'export')
            if head == 'tick':
                self.assertEqual(stmt.kind, 'repeat')
                stmt, = stmt.args[1]
            self.assertEqual(stmt.kind, 'rule' if head == 'export' else head)
            kinds.add(stmt.kind)
        self.assertEqual(len(kinds), 40)

    def test_event_evidence(self):
        claim = 'gate threshold 1 propose claim("work") by sam as q '
        for name in ('line3', 'line3a'):
            proof = f'promote q when evidence >= 1 with log_ref(#{name})'
            world = c.run(claim + proof, events={name: {"registrar": name, "about": ("q",)}})
            if name == 'line3':
                self.assertEqual(world.errors, [c.VerifyError('missing-evidence:', 'q', name)])
            else:
                self.assertEqual(world.proposals['q'].status, 'promoted')

    def test_rejections(self):
        for source, diagnostic in [
            ('let v = 1 < 2 < 3', 'unknown statement'), ('log "x";', 'unknown statement'),
            ('let v = 1.5', 'unknown statement'), ('actor a$b', 'unknown statement'),
            ("log 'one'", 'expected STRING'), ('actor 1abc', 'expected IDENT'),
            ('let v = [1,]', 'expected IDENT'), ('limits {x:1,}', 'expected IDENT'),
            ('let v = f(1)', 'unknown-func:'), ('let v = f("a","b")', 'unknown-func:'),
            ('hold a b x0', 'invalid count: 0'), ('hold a b x03', 'invalid count: 03'),
            ('hold a b x 03', 'invalid count: 03'), ('discard ore x 3 by sam', 'expected by'),
            ('recipe r consumes ore x 3 produces tin', 'expected produces'),
            ('worth ore = 0', 'invalid-worth:'), ('source ore budget -1', 'invalid-source:'),
            ('gate threshold 0', 'invalid-gate:'), ('version 6.1 and true', 'invalid-version:'),
            ('version 6.1 or false', 'invalid-version:'), ('emit line3', 'reserved-event:'),
            ('on line03 {}', 'reserved-event:'), ('let v = [1][-1]', 'list-index:'),
            ('narrate "s"', 'author-effect-in-runtime:'), ('hold a b x1', 'declaration-only'),
            ('tick { setup {} }', 'setup must be first'), ('if true { limits {} }', 'top level'),
        ]:
            with self.subTest(source=source):
                with self.assertRaisesRegex((c.ProgramError, c.TypeError), diagnostic):
                    c.typecheck(source)


if __name__ == '__main__':
    unittest.main()
