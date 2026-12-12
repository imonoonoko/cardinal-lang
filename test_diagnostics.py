"""Source positions through the public Cardinal entry points."""
import unittest

import cardinal as c
from persistence import serialize_world, deserialize_world, world_hash


class DiagnosticsTests(unittest.TestCase):
    def check_span(self, source, error, line, column, fragment):
        excerpt = source.splitlines()[line - 1]
        self.assertEqual((error.line, error.column), (line, column))
        self.assertEqual(error.excerpt, excerpt)
        self.assertEqual(source[error.start:error.end], fragment)
        end = column + len(fragment)
        self.assertEqual((error.end_line, error.end_column), (line, end))
        expected = (f"line {line}, column {column} (span {line}:{column}-{line}:{end}): "
                    f"{error}\n{excerpt}\n" + " " * (column - 1) + "^" * max(1, len(fragment)))
        self.assertEqual(error.diagnostic(), expected)
        self.assertEqual(c.format_diagnostic(error, source), expected)

    def test_parser(self):
        for fragment, token, column, message in [
            ('log "開', '"', 7, 'unterminated string'),
            ('propose "雪" as p', 'as', 15, 'expected by'),
        ]:
            source = '// 注\r\n  ' + fragment
            with self.subTest(fragment=fragment), self.assertRaises(c.ProgramError) as caught:
                c.run(source)
            self.check_span(source, caught.exception, 2, column, token)
            self.assertEqual(str(caught.exception), 'line 2: ' + message)

    def test_types(self):
        for before, statement, reason in [
            ('', 'propose absent by a as p', 'undeclared rule: absent'),
            ('tick {', 'let x = missing', 'undefined-name: missing'),
            ('tick { let x = 1 }', 'let y = x', 'scope-escape: x'),
            ('', 'let x = 1 + "a"', 'type-mismatch:'),
            ('propose true by a as p', 'propose false by a as p', 'repeated proposal p'),
            ('', 'proc p() { call p() }', 'recursive-proc: p'),
            ('', 'if 1 {}', 'non-bool-condition:'),
        ]:
            source = before + '\n    ' + statement + ('\n}' if before == 'tick {' else '')
            with self.subTest(reason=reason), self.assertRaises(c.TypeError) as caught:
                c.typecheck(source)
            self.check_span(source, caught.exception, 2, 5, statement)
            self.assertTrue(str(caught.exception).startswith('line 2: ' + reason))

    def test_execution(self):
        for before, statement, reason in [
            ('', 'let n = 10 / count(a, ore)', 'division by zero'),
            ('if false { propose true by a as p }', 'propose status of p by a as q',
             'proposal unavailable: p'),
        ]:
            source = before + '\n  ' + statement
            with self.subTest(reason=reason), self.assertRaises(c.ProgramError) as caught:
                c.resume(c.World(), source)
            self.assertIs(type(caught.exception), c.ProgramError)
            self.assertEqual(str(caught.exception), 'line 2: ' + reason)
            self.check_span(source, caught.exception, 2, 3, statement)

    def test_verification_and_persistence(self):
        promote = 'promote p when evidence >= 2 with witness(sam)'
        source = f'propose true by a as p\n  {promote}\n    {promote}'
        for witnesses, reason in [([], 'missing-evidence: sam'),
                                  ({'sam': {"registrar": 'sam', 'about': ('p',)}}, 'below-threshold: count=1 < threshold=2')]:
            world = c.run(source, witnesses=witnesses)
            restored = deserialize_world(serialize_world(world))
            self.assertEqual(world_hash(restored), world_hash(world))
            for result in (world, restored):
                self.assertEqual(result.proposals['p'].line, 1)
                for line, column, message in [(2, 3, reason), (3, 5, 'invalid-state: promote not allowed from quarantined')]:
                    error = result.errors[line - 2]
                    self.check_span(source, error, line, column, promote)
                    self.assertEqual(str(error), message)
                    self.assertEqual(result.proposals['p'].reasons[line - 2], message)

    def test_same_line_nested_statement(self):
        source = 'tick { let x = 1 let x = 2 }'
        with self.assertRaises(c.TypeError) as caught:
            c.typecheck(source)
        self.check_span(source, caught.exception, 1, 18, 'let x = 2')

    def test_amend_header(self):
        header = 'amend p layer L0 by a origin user {'
        source = '  ' + header + '\n    log "trial"\n}'
        world = c.run(source)
        error, = world.errors
        self.check_span(source, error, 1, 3, header)
        self.assertEqual(world.patches['p'].reasons, ['layer-violation: L0 is not amendable from inside'])
        with self.assertRaises(c.ProgramError) as caught:
            c.parse_amend_fragment('  log "trial"')
        self.check_span('  log "trial"', caught.exception, 1, 3, 'log "trial"')

    def test_normal_and_optional_source(self):
        self.assertEqual(c.run('propose 3 by a as p').proposals['p'].value, 3)
        self.assertEqual(c.ProgramError('message').diagnostic(), 'message')
        error = c.VerifyError('code:', 'p', 'detail', line=1, column=2)
        self.assertTrue(error.diagnostic(' abc').endswith('\n abc\n ^'))


if __name__ == '__main__':
    unittest.main()
