import unittest

from cardinal import ProgramError, TypeError, run, typecheck


class Procedures(unittest.TestCase):
    def test_forge_twice(self):
        source = ('worth ore = 1 worth blade = 1 recipe make-blade consumes ore produces blade setup { hold smith ore x2 } call work() tick { call work() } '
                  'proc work() { call forge_one() } '
                  'proc forge_one() { forge make-blade by smith }')
        world = run(source)
        self.assertEqual(world.inventory, {("smith", "ore"): 0, ("smith", "blade"): 2})
        with self.assertRaisesRegex(TypeError, "unbacked-forge"):
            typecheck(source.replace("x2", "x1"))
        with self.assertRaisesRegex(TypeError, "borrow-violation:.*via proc work"):
            typecheck(source + " view smith blade as b in { tick { call work() } }")

    def test_typed_arguments(self):
        world = run('''gate threshold 1 setup { hold smith ore x1 }
            proc report(n: int, ok: bool, text: str) {
                if ok { propose text by smith as p
                        promote p when evidence >= n with witness(w) }
            }
            view smith ore as b in { if b == 1 { call report(b, true, "ready") } }''', witnesses={"w": {"registrar": "w", "about": ["p"]}})
        self.assertEqual(world.proposals["p"].value, "ready")
        self.assertEqual(world.proposals["p"].status, "promoted")

    def test_diagnostics(self):
        for source, error in [
            ("proc p(x:int) {} call p()", "arity-mismatch"),
            ("proc p(x:int) {} call p(false)", "type-mismatch"),
            ("call absent()", "unknown-proc"),
            ("proc p(x:int,x:int) {} call p(1,2)", "repeated-binding: x"),
            ('proc p(x:int) {} rule x "" call p(1)', "repeated-binding: x"),
            ("proc p(x:int) { let x = 1 } call p(1)", "repeated-binding: x"),
            ("let x = 1 proc p() { let y = x } call p()", "undefined-name: x"),
            ("proc p() { let x = 1 } call p() let y = x", "scope-escape: x"),
            ("proc p() { propose 1 by a as id } call p() call p()", "repeated proposal"),
            ("proc p() {} proc p() {}", "repeated proc p"),
            ('proc p() {} rule p ""', "line 1: repeated proc p"),
            ("if true { proc p() {} }", "only allowed at top level"),
            ('proc p() { let x = missing if false { actor a } } call p()', "actor is not allowed inside proc"),
            ("author { proc p() {} }", "author block allows only author effects: proc"),
            ("setup { call p() }", "setup accepts only hold"),
        ]:
            with self.subTest(source=source), self.assertRaisesRegex(TypeError, error):
                typecheck(source)
        with self.assertRaisesRegex(ProgramError, "invalid parameter type: actor"):
            typecheck("proc p(x:actor) {}")
        typecheck("proc unused() { call absent() let invalid = missing }")

    def test_cycles(self):
        for source in (
            "proc p() { call p() }",
            "proc p() { tick { call q() } } proc q() { call p() }",
            "proc p() { if false { call q() } } proc q() { call r() } proc r() { call p() }",
        ):
            with self.subTest(source=source), self.assertRaisesRegex(TypeError, "recursive-proc: p"):
                typecheck(source)

    def test_author_isolation(self):
        for source, error in [
            ("proc p() { invent 1 by a as id }", "author-effect-in-runtime"),
            ("proc p() author {} call p()", "author-effect-in-runtime"),
            ("proc p() author {} proc q() { call p() }", "author-effect-in-runtime"),
            ("proc p() {} author { call p() }", "runtime-effect-in-author"),
            ("proc p() {} proc q() author { call p() }", "runtime-effect-in-author"),
            ("proc p() author { propose 1 by a as id }", "runtime-effect-in-author"),
        ]:
            with self.subTest(source=source), self.assertRaisesRegex(TypeError, error):
                typecheck(source)

    def test_author_evidence(self):
        source = '''proc tell(x:str) author { narrate "news" invent x by a as p }
                    proc repeat(y:str) author { call tell(y) }
                    author { call repeat("rumor") }'''
        world = run(source)
        self.assertFalse(world.facts)
        self.assertEqual(world.proposals["p"].value, "rumor")
        self.assertEqual([entry["provider"] for entry in world.log], ["mock"] * 4)
        self.assertEqual(world.log[2]["narration"], "news")
        promote = " promote p when evidence >= 2 with witness(w), witness(zoe)"
        self.assertFalse(run(source + promote).facts)
        self.assertIn("p", run(source + promote, witnesses={"w": {"registrar": "w", "about": ("p",)}, "zoe": {"registrar": "zoe", "about": ("p",)}}).facts)

    def test_amend(self):
        source = '''proc work() { propose 2 by a as p }
                    amend fix layer L2 by a origin user { call work() }'''
        world = run(source)
        self.assertEqual(world.patches["fix"].status, "promoted")
        self.assertEqual(world.proposals["p"].value, 2)
        patch = run(source.replace("work() { propose 2 by a as p }", "work() author {}")).patches["fix"]
        self.assertEqual(patch.status, "quarantined")
        self.assertIn("author-effect-in-runtime", patch.reasons[0])

    def test_rng(self):
        source = "proc draw(n:int) { let x = rng(n) } call draw(7) call draw(7)"
        world = run(source)
        self.assertEqual(world, run(source))
        self.assertEqual(world.rng_log, run("let x = rng(7) let y = rng(7)").rng_log)


if __name__ == "__main__":
    unittest.main()
