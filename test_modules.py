import re
import unittest

from cardinal import ProgramError, TypeError, resume, run, typecheck


LAW = '''module law
setup { hold tom wheat x2 }
export actor tom
export rule delivery "delivery"
export rule reserve "reserve"
actor clerk
rule ledger "ledger"
proc file_record() {}
export proc record() { propose ledger by clerk as record_id }
'''
PROMOTE = 'promote q1 when evidence >= 2 with witness(milla), log_ref(#event42)'


def outcome(world):
    proposals = {pid: (p.status, p.value, p.evidence) for pid, p in world.proposals.items()}
    return world.facts, proposals, world.inventory, world.errors


class Modules(unittest.TestCase):
    def assert_type_error(self, source, modules, message):
        with self.assertRaisesRegex(TypeError, "^" + re.escape(message) + "$"):
            typecheck(source, modules=modules)

    def test_equivalence_and_determinism(self):
        split = f'import law\npropose delivery by tom as q1\n{PROMOTE}'
        single = ('setup { hold tom wheat x2 }\nactor tom\nrule delivery "delivery"\n'
                  f'propose delivery by tom as q1\n{PROMOTE}')
        evidence = dict(witnesses={"milla": {"registrar": "milla", "about": ("q1",)}}, events={"event42": {"registrar": "event42", "about": ("q1",)}})
        reference = outcome(run(single, modules=None, **evidence))
        for _ in range(2):
            world = run(split, modules={"law": LAW}, **evidence)
            self.assertEqual(outcome(world), reference)
            self.assertEqual(world.proposals["q1"].status, "promoted")
        self.assertEqual(outcome(run(single, **evidence)), reference)

    def test_private_names(self):
        for stmt, name in [
            ("propose ledger by tom as p", "ledger"),
            ("propose ledger + 1 by tom as p", "ledger"),
            ("if ledger == 1 {}", "ledger"),
            ('propose "record" by clerk as p', "clerk"),
            ("call file_record()", "file_record"),
            ("worth wheat = 1 worth flour = 1 recipe make-flour consumes wheat produces flour forge make-flour by clerk", "clerk"),
            ("amend law_patch layer L2 by clerk origin user {}", "clerk"),
        ]:
            with self.subTest(stmt=stmt):
                self.assert_type_error(f"import law\n{stmt}", {"law": LAW},
                                       f"line 2: private-name: {name} is private to module law")

    def test_private_names_in_definition_context_and_shadowing(self):
        world = run('import law call record() let ledger = 42 propose ledger by tom as bound '
                    'view tom wheat as ledger in { propose ledger by tom as borrowed }',
                    modules={"law": LAW})
        self.assertEqual(world.proposals["record_id"].value, "ledger")
        self.assertEqual(world.proposals["record_id"].actor, "clerk")
        self.assertEqual(world.proposals["bound"].value, 42)
        self.assertEqual(world.proposals["borrowed"].value, 2)

    def test_selective_import(self):
        modules = {"law": LAW}
        self.assert_type_error("import law (tom, delivery)\npropose reserve by tom as p", modules,
                               "line 2: private-name: reserve is private to module law")
        self.assert_type_error("import law (ledger)", modules,
                               "line 1: private-name: ledger is private to module law")
        for imports in ("import law (tom) import law (reserve)", "import law import law (tom)"):
            world = run(imports + " propose reserve by tom as p", modules=modules)
            self.assertEqual(world.proposals["p"].value, "reserve")
            self.assertEqual(world.inventory["tom", "wheat"], 2)

    def test_resolution_errors(self):
        self.assert_type_error("\nimport absent", {}, "line 2: unknown-module: absent")
        self.assert_type_error("import a", {"a": "\nmodule b"},
                               "line 2: module-name-mismatch: declared b but imported as a")
        self.assert_type_error("import a", {"a": "import b", "b": "import a"}, "line 1: circular-import: a")
        self.assert_type_error("import a", {"a": "import a"}, "line 1: circular-import: a")
        self.assert_type_error("import law actor tom", {"law": LAW}, "line 1: repeated actor tom")
        with self.assertRaisesRegex(TypeError, "repeated rule delivery"):
            typecheck('import law rule delivery ""', modules={"law": LAW})

    def test_statement_restrictions(self):
        self.assert_type_error("import a", {"a": 'module a\npropose "x" by tom as p'},
                               "line 2: module-statement: propose is not allowed in module a")
        self.assert_type_error("import a", {"a": "setup {} setup {}"}, "line 1: setup must be first")
        self.assert_type_error("import a", {"a": "actor tom setup {}"}, "line 1: setup must be first")
        with self.assertRaisesRegex(ProgramError, "^line 2: export requires a declaration$"):
            typecheck('\nexport propose "x" by tom as p')
        for block in ("tick", "if true", "view tom ore as n in", "author", "proc p()",
                      "amend p layer L2 by tom origin user", "setup"):
            for directive in ("import", "module"):
                with self.subTest(block=block, directive=directive):
                    self.assert_type_error(f"{block} {{\n{directive} a\n}}", {},
                                           f"line 2: {directive} is only allowed at top level")

    def test_setup_diamond_order(self):
        modules = {"base": "setup { hold tom ore x1 }",
                   "left": "import base setup { hold tom left x1 }",
                   "right": "import base setup { hold tom right x1 }"}
        world = run("import left import right worth ore = 1 worth blade = 1 recipe make-blade consumes ore produces blade setup { hold tom main x1 } "
                    "forge make-blade by tom", modules=modules)
        self.assertEqual(world.inventory, {("tom", "ore"): 0, ("tom", "blade"): 1,
                                          ("tom", "left"): 1, ("tom", "right"): 1,
                                          ("tom", "main"): 1})
        self.assertEqual([entry["statement"] for entry in world.log[:4]],
                         [f"hold tom {name} x1" for name in ("ore", "left", "right", "main")])

    def test_nested_import_and_author(self):
        modules = {"law": LAW, "behavior": '''import law (tom, delivery)
            export proc deliver() { propose delivery by tom as p }
            export proc invent_delivery() author { invent delivery by tom as idea }'''}
        world = run("import behavior call deliver() author { call invent_delivery() }", modules=modules)
        self.assertEqual(world.proposals["p"].value, "delivery")
        self.assertTrue(world.proposals["idea"].generated)
        self.assert_type_error("import behavior\npropose delivery by tom as p", modules,
                               "line 2: private-name: delivery is private to module law")

    def test_resume_and_amend_visibility(self):
        setup = "setup { hold tom wheat x2 }"
        world = run("import law", modules={"law": LAW})
        fragment = ('import law\namend allowed layer L2 by tom origin user { call record() }\n'
                    'amend denied layer L2 by tom origin user { propose ledger by tom as p }')
        self.assertIs(resume(world, fragment, modules={"law": LAW.replace(setup, "")}), world)
        self.assertEqual(world.inventory["tom", "wheat"], 2)
        self.assertEqual(world.patches["allowed"].status, "promoted")
        self.assertIn("record_id", world.proposals)
        self.assertEqual(world.patches["denied"].status, "quarantined")
        self.assertEqual(world.patches["denied"].reasons,
                         ["line 3: private-name: ledger is private to module law"])


if __name__ == "__main__":
    unittest.main()
