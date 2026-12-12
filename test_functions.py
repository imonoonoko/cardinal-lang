"""U2 pure functions, collection operations, and their public execution paths."""
import hashlib
import unittest
from pathlib import Path

import cardinal as c
import formatter
import persistence as p
from run_scenarios import check


AGGREGATION = Path(__file__).with_name("scenarios") / "aggregation.cardl"
FUNCS = """
func inc(x: int): int = x + 1
func positive(x: int): bool = x > 0
func add(a: int, b: int): int = a + b
func append(xs: list[int], x: int): list[int] = xs + [x]
"""
WITNESSES = {w: {"registrar": w, "about": ("edit", "stock")} for w in ("sam", "zoe")}


class Functions(unittest.TestCase):
    def rejects(self, source, code):
        with self.subTest(source=source), self.assertRaisesRegex(c.TypeError, code):
            c.typecheck(source)

    def test_application(self):
        source = """
let xs = pair(rng(7), rng(2))
if yes() { propose greet(label()) by tom as q }
propose xs by tom as draws
func yes(): bool = true
func greet(s: str): str = s + "!"
func label(): str = "hi"
func pair(a: int, b: int): list[int] = [a, b]
"""
        world = c.run(source)
        self.assertEqual(world.proposals["q"].value, "hi!")
        self.assertEqual([d["seed"] for d in world.rng_log], [7, 2])
        self.assertEqual(world.proposals["draws"].value, [d["value"] for d in world.rng_log])
        self.assertEqual(c.run('func f(x:str):int=1 propose f("s") by a as q').proposals["q"].value,
                         'f("s")')

    def test_collections(self):
        for xs, values in (("[-1,2,1]", [-1, 2, 1]), ("[]", [])):
            for arg in (xs, "items"):
                targets = {"mapped": (f"map({arg},inc)", [x + 1 for x in values]),
                           "kept": (f"filter({arg},positive)", [x for x in values if x > 0]),
                           "packed": (f"fold({arg},[],append)", values),
                           "added": (f"fold({arg},10,add)", 10 + sum(values)),
                           "total": (f"sum({arg})", sum(values))}
                if values:
                    targets["largest"] = (f"max({arg})", max(values))
                source = FUNCS + f"let items={xs} let inc=false\n"
                source += "\n".join(f"propose {expr} by a as {pid}" for pid, (expr, _) in targets.items())
                world = c.run(source)
                self.assertEqual({k: v.value for k, v in world.proposals.items()},
                                 {k: value for k, (_, value) in targets.items()})

    def test_aggregation(self):
        self.assertTrue(check("aggregation"))

    def test_purity(self):
        for expr, construct in [('count(a,b)', "count"), ('rng(0)', "rng"),
                                ('origin of q', "origin"), ('status of q', "status"),
                                ('claim("x")', "call")]:
            self.rejects(f"func f():int={expr}", "impure-func: f uses " + construct)
        self.rejects("let a=1 func f():int=a", "undefined-name:")
        self.rejects('rule a "r" func f():str=a', "rule reference")
        self.rejects("func f(x:int,x:bool):int=1", "repeated-binding:")
        self.rejects('func f(x:int):int=x rule x "r"', "repeated-binding:")

    def test_cycles(self):
        self.rejects("func f():int=f()", "recursive-func: f")
        self.rejects("func f(x:int):int=sum(map([x],g)) func g(x:int):int=f(x)", "recursive-func: f")

    def test_second_class(self):
        for expr in ("inc", "inc(inc)", "[inc]"):
            self.rejects(FUNCS + "let f=" + expr, "undefined-name:")
        for expr in ("f()", "map([],f)"):
            self.rejects("proc f() {} let x=" + expr, "not-a-func:")
            self.rejects("let x=" + expr, "unknown-func:")

    def test_types(self):
        self.rejects(FUNCS + "let x=inc()", "arity-mismatch: func inc expects 1")
        for expr in ("inc(true)", "map([1],add)", "filter([1],inc)", "fold([1],false,add)",
                     'sum(["x"])', "map(1,inc)", "map([1],wrap)"):
            self.rejects(FUNCS + "func wrap(x:int):list[int]=[x] let x=" + expr, "type-mismatch:")
        self.rejects("func f():bool=1", "type-mismatch:")
        c.typecheck("func f():list[str]=[]")
        self.rejects('if len(map([claim("x")],f)) > 0 {} func f(x:str):str=x', "condition-claim:")
        self.rejects('rule r "r" if f(r) {} func f(x:str):bool=true', "condition-rule:")

    def test_empty_max(self):
        self.rejects("let x=max([])", "empty-max:")
        with self.assertRaisesRegex(c.ProgramError, "empty-max: max of empty list") as caught:
            c.run(FUNCS + "\nlet x=max(filter([-1],positive))")
        self.assertIs(type(caught.exception), c.ProgramError)

    def test_steps(self):
        source = "func f(x:int):int=sum([x,x])\npropose sum(map([1,f(2)],f)) by a as q"
        self.assertEqual(c.run(source).usage["steps"], 2 + 1 + 6 + 2 + 2)
        with self.assertRaisesRegex(c.LimitError, "limit-exceeded: steps exceeded 3") as caught:
            c.run("limits {steps:3}\nlet x=\n sum([1,2,3,4])")
        self.assertEqual(caught.exception.line, 3)
        world = c.run("func f():int=sum([1,2]) if sum([f()]) == 3 {} repeat f() {}")
        self.assertEqual(world.usage["steps"], 12)
        world = c.run("limits {steps:3} amend edit layer L3 by a origin user {let x=sum([1,2,3])}")
        self.assertEqual(world.patches["edit"].status, "quarantined")
        self.assertIn("limit-exceeded: steps exceeded 3", world.patches["edit"].reasons)

    def test_replay(self):
        world, replay = p.run_with_replay(AGGREGATION.read_text(), witnesses=WITNESSES)
        self.assertEqual(p.world_hash(p.deserialize_world(p.serialize_world(world))), p.world_hash(world))
        self.assertEqual(p.replay_world(replay), world)

    def test_addresses_and_amend(self):
        original = "func f(x:int):int=x"
        edited = "func f(x:int):int=x+1"
        def address(source):
            return c.definition_hashes(source)["func", "f"]
        self.assertEqual(address(original), hashlib.sha256(b"func f(x: int) : int = x").hexdigest())
        self.assertEqual(address(original), address("func f ( x : int ) : int = x"))
        self.assertNotEqual(address(original), address(edited))
        self.assertNotEqual(address(original), address(original.replace("x", "y")))
        self.assertNotEqual(address("func f():list[int]=[]"), address("func f():list[str]=[]"))
        world = c.run(original + " amend edit layer L1 by a origin user with witness(sam), witness(zoe) {"
                      + edited + "} propose f(1) by a as q",
                      witnesses={w: {"registrar": w, "about": ["edit"], "expression": "{ func f(x: int) : int = (x + 1) }"}
                                 for w in WITNESSES})
        self.assertEqual(world.patches["edit"].definition_changes,
                         (dict(kind="func", name="f", before=address(original), after=address(edited)),))
        self.assertEqual(world.proposals["q"].value, 2)

    def test_modules(self):
        modules = {"m": "module m func hidden(x:int):int=x+1 export func f(x:int):int=hidden(x)"}
        world = c.run("import m(f) propose f(2) by a as q", modules=modules)
        self.assertEqual(world.proposals["q"].value, 3)
        for expr in ("hidden(1)", "map([],hidden)"):
            with self.assertRaisesRegex(c.TypeError, "private-name: hidden"):
                c.typecheck("import m let x=" + expr, modules)

    def test_format(self):
        for source in (AGGREGATION.read_text(), FUNCS + "propose fold(map([1],inc),0,add) by a as q"):
            formatted = formatter.format_source(source)
            self.assertEqual(formatted, formatter.format_source(formatted))
            worlds = [c.run(s, witnesses=WITNESSES) for s in (source, formatted)]
            self.assertEqual(worlds[0].proposals, worlds[1].proposals)
            self.assertEqual(worlds[0].facts, worlds[1].facts)


if __name__ == "__main__":
    unittest.main()
