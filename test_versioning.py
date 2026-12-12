"""N9 language version declarations and compatibility."""
import json
import unittest

import cardinal as c
import persistence as p


BODY = '\npropose 1 by tom as q\npromote q when evidence >= 2 with witness(milla), witness(zoe)'
WITNESSES = {"milla": {"registrar": "milla", "about": ("q",)}, "zoe": {"registrar": "zoe", "about": ("q",)}}


class VersioningTests(unittest.TestCase):
    def test_public_version(self):
        self.assertEqual(c.LANGUAGE_VERSION, (10, 0))
        self.assertEqual(c.language_version(), "10.0")

    def test_compatible_programs(self):
        # Preserve statement line numbers because they are part of the world log.
        plain = c.run(BODY, witnesses=WITNESSES)
        self.assertIn("q", plain.facts)
        self.assertEqual(plain.usage["steps"], 2)
        for version in ("10.0", "010.00"):
            source = "version " + version + BODY
            with self.subTest(version=version):
                self.assertEqual(c.typecheck(source)[0].kind, "version")
                self.assertEqual(c.run(source, witnesses=WITNESSES), plain)

    def assert_rejected(self, source, prefix, line, modules=None):
        for check in (c.typecheck, c.run):
            with self.assertRaises(c.TypeError) as caught:
                check(source, modules=modules)
            self.assertTrue(str(caught.exception).startswith(prefix), str(caught.exception))
            self.assertEqual(caught.exception.line, line)

    def test_incompatible(self):
        for version in ("1.9", "2.1", "0.9", "3.0", "3.1", "4.0", "5.0", "5.1", "6.0", "6.1", "7.0", "7.1", "7.2", "7.3", "7.4", "7.5", "7.6", "7.7", "8.0", "8.1", "9.3", "9.4", "10.1"):
            with self.subTest(version=version):
                self.assert_rejected("\nversion " + version,
                                     f"incompatible-version: program requires {version}, runtime is 10.0", 2)

    def test_invalid_syntax(self):
        for value in ('"2.0"', "2.0.1", "-1.0", "1.-1", "1 + 2", "2.0 + 2", "2.0 or true", ""):
            with self.subTest(value=value):
                self.assert_rejected("version " + value, "invalid-version:", 1)
        with self.assertRaises(c.ProgramError):
            c.typecheck("let x = 2.0")

    def test_placement(self):
        self.assert_rejected("version 10.0\nversion 1.0", "repeated-version:", 2)
        self.assert_rejected('log "ok"\nversion 10.0', "invalid-version:", 2)
        modules = {"m": "module m"}
        c.typecheck("version 10.0\nimport m", modules)
        self.assert_rejected("import m\nversion 10.0", "invalid-version:", 2, modules)
        self.assert_rejected("import m", "line 2: module-statement:", 2,
                             {"m": "module m\nversion 10.0"})

    def test_block_placement(self):
        for header in ("tick", "view tom wood as v in", "if true", "if false {} else",
                       "amend p layer L2 by tom origin user", "author", "proc f()", "setup"):
            with self.subTest(header=header):
                self.assert_rejected(header + " {\nversion 10.0\n}", "invalid-version:", 2)

    def test_persistence(self):
        world = c.run("version 10.0" + BODY, witnesses=WITNESSES)
        saved = p.serialize_world(world)
        self.assertEqual(json.loads(saved)["version"], 2)
        self.assertEqual(p.world_hash(p.deserialize_world(saved)), p.world_hash(world))

    def test_determinism(self):
        source = "version 10.0" + BODY
        self.assertEqual(c.run(source), c.run(source))
        errors = []
        for _ in range(2):
            with self.assertRaises(c.TypeError) as caught:
                c.run("version 3.1" + BODY)
            errors.append(caught.exception.diagnostic())
        self.assertEqual(*errors)


if __name__ == "__main__":
    unittest.main()
