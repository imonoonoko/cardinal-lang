import pkgutil
import unittest
from pathlib import Path

import cardinal


class NoAutomigrationTests(unittest.TestCase):
    def test_no_migration_api_or_module(self):
        for names in (cardinal.__all__, dir(cardinal)):
            self.assertEqual([name for name in names if "migrat" in name.lower()], [])
        modules = pkgutil.iter_modules([str(Path(cardinal.__file__).parent)])
        self.assertEqual([m.name for m in modules
                          if not m.name.startswith("test_") and "migrat" in m.name.lower()], [])

    def test_declaration_rewrite_leaves_old_evidence_unbound(self):
        source = ("version 8.0\n"
                  "propose 1 by tom as q\n"
                  "promote q when evidence >= 2 with witness(a), witness(b)")
        for _ in range(2):
            with self.assertRaisesRegex(cardinal.TypeError,
                                        r"^incompatible-version: program requires 8\.0, runtime is 10\.0\b"):
                cardinal.run(source, witnesses=("a", "b"))

        rewritten = source.replace("version 8.0", "version 10.0", 1)
        with self.assertRaisesRegex(ValueError, "missing-registrar"):
            cardinal.run(rewritten, witnesses=("a", "b"))


if __name__ == "__main__":
    unittest.main()
