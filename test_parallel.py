"""Ordinal commit and host-selected parallel expression evaluation."""
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

if __package__:
    from . import cardinal, persistence, run_scenarios
else:
    import cardinal
    import persistence
    import run_scenarios


def observations(name, **strategy):
    outcomes = []

    def record(*args, **kwargs):
        try:
            world = cardinal.run(*args, **kwargs, **strategy)
        except cardinal.ProgramError as error:
            outcomes.append((type(error), str(error), error.line, error.column,
                             error.end_line, error.end_column, error.start, error.end))
            raise
        outcomes.append((persistence.serialize_world(world).encode("utf-8"), world.log,
                         list(map(str, world.errors)), dict(world.usage)))
        return world

    with patch.object(run_scenarios, "run", record):
        passed = run_scenarios.check(name)
    return passed, outcomes


class SequentialCommitBaseline(unittest.TestCase):
    def test_scenarios(self):
        for name in run_scenarios.SCENARIOS:
            with self.subTest(scenario=name):
                with patch.object(cardinal, "_certified", return_value=False):
                    passed, expected = observations(name)
                self.assertTrue(passed)
                self.assertTrue(expected)
                self.assertEqual(observations(name, parallel=False), (True, expected))
                for workers in (1, 2, 4):
                    with self.subTest(workers=workers):
                        self.assertEqual(observations(name, parallel=True, workers=workers),
                                         (True, expected))


def observed(world):
    return (persistence.serialize_world(world).encode("utf-8"), world.log,
            list(map(str, world.errors)), dict(world.usage))


class ParallelEvaluation(unittest.TestCase):
    def compare(self, source):
        expected = cardinal.run(source, parallel=False)
        for workers in (1, 2, 4):
            with self.subTest(workers=workers):
                actual = cardinal.run(source, parallel=True, workers=workers)
                self.assertEqual(observed(actual), observed(expected))
                self.assertEqual((actual.rng_log, actual.rng_state),
                                 (expected.rng_log, expected.rng_state))
        return expected

    def test_combinators_and_expressions(self):
        world = self.compare("""
setup { hold a ore x3 }
func inc(x:int):int=x+1
func pos(x:int):bool=x>0
func sub(x:int,y:int):int=x - y
let xs=map([count(a,ore), -2, 5],inc)
let ys=filter(xs,pos)
let total=sum(ys)
let largest=max(map(ys,inc))
propose [total, largest, fold(ys,10,sub), sub(inc(total),inc(largest))*2] by a as q
""")
        self.assertEqual(world.proposals["q"].value, [10, 7, 0, 6])

    def test_short_circuit_and_rng(self):
        world = self.compare("""
func inc(x:int):int=x+1
let zero=0
let skip=[false and 1/zero>0, true or 1/zero>0]
let xs=map([rng(3),rng(3)],inc)
propose rng(3)+sum(xs) by a as q
""")
        self.assertEqual([entry["draw"] for entry in world.rng_log], [1, 2, 3])

    def test_transitive_rng_exclusion(self):
        # A source program cannot declare an rng-using func under U2.
        source = "func draw(x:int):int=rng(x) func f(x:int):int=draw(x) let xs=map([1,2],f)"
        with self.assertRaisesRegex(cardinal.TypeError, "impure-func"):
            cardinal.run(source, parallel=True)
        draw, f, stmt = cardinal.Parser(source).parse()
        checker = SimpleNamespace(funcs={"draw": draw, "f": f}, columns={})
        self.assertFalse(cardinal._certified((stmt.args[-1],), checker))

    def test_relation_input(self):
        world = self.compare("""
setup { hold a ore x3 }
rule stocked "stock" { stocked(m) :- stock(_,m,_) }
propose [len(listof stocked),1] by a as q
""")
        self.assertEqual(world.proposals["q"].value, [1, 1])

    def test_derived_closure_and_duplicate_charges(self):
        source = (Path(__file__).parent / "scenarios/derived_rules.cardl").read_text()
        direct = "needs(m, s) :- produces(r, m, _), consumes(r, s, _)"
        baseline = self.compare(source)
        duplicate = self.compare(source.replace(direct, direct + "\n    " + direct))
        self.assertEqual(duplicate.proposals["before"].value, ["ore"])
        self.assertEqual(duplicate.proposals["after"].value, ["metal"])
        self.assertEqual(baseline.usage, dict(steps=57, author=0, evidence=0))
        self.assertEqual(duplicate.usage, dict(steps=69, author=0, evidence=0))

    def test_concurrent_clause_joins(self):
        barrier = threading.Barrier(2)
        compute = cardinal._clause_candidates
        reads = []

        def overlap(clause, rows, snapshot, context):
            reads.append((clause[0], len(rows["direct"])))
            barrier.wait(timeout=5)
            return compute(clause, rows, snapshot, context)

        source = ('setup { hold a ore x1 } '
                  'rule direct "" { direct(m) :- stock(_,m,_) } '
                  'rule indirect "" { indirect(m) :- direct(m) } '
                  'propose listof indirect by gm as q')
        with patch.object(cardinal, "_clause_candidates", overlap):
            world = cardinal.run(source, parallel=True, workers=2)
        self.assertEqual(world.proposals["q"].value, ["ore"])
        for name in ("direct", "indirect"):
            self.assertEqual([size for clause, size in reads if clause == name], [0, 1, 1])

    def test_derived_limit_discards_stratum(self):
        source = ('setup { hold a b x1 hold b c x1 hold c d x1 }\n'
                  'rule path "" { path(x,y) :- stock(x,y,_) '
                  'path(x,y) :- stock(x,y,_) path(x,z) :- path(x,y),path(y,z) }\n'
                  'propose path("a","d") by gm as q')
        world = self.compare(source)
        self.assertIs(world.proposals["q"].value, True)
        self.assertEqual(world.usage["steps"], 3 + 6 + 16)

        snapshots = []
        build = cardinal._base_relations

        def capture(*args):
            rows = build(*args)
            snapshots.append(rows)
            return rows

        with patch.object(cardinal, "_base_relations", capture):
            setup, fragment = source.split("\n", 1)
            fragment = "\n" + fragment
            error = self.compare_failure(fragment, 8, cardinal.LimitError, 3, 9, setup + fragment.split("propose")[0])
        self.assertEqual(error.start, fragment.index("propose"))
        self.assertTrue(snapshots)
        self.assertTrue(all(not rows["path"] for rows in snapshots))

    def test_concurrent_element_computation(self):
        compute = cardinal._compute_element
        for expr in ("map(xs,inc)", "filter(xs,pos)", "sum([1,2])", "max([1,2])",
                     "sub(1,2)", "1+2"):
            with self.subTest(expr=expr):
                barrier = threading.Barrier(2)
                caller = threading.get_ident()
                ordinals = []

                def overlap(*args):
                    self.assertNotEqual(threading.get_ident(), caller)
                    self.assertIsInstance(args[2], cardinal._WorkerSnapshot)
                    ordinals.append(args[0])
                    barrier.wait(timeout=5)
                    return compute(*args)

                source = ("func inc(x:int):int=x+1 func pos(x:int):bool=x>0 "
                          "func sub(x:int,y:int):int=x let result="
                          + expr.replace("xs", "[1,2]"))
                with patch.object(cardinal, "_compute_element", overlap):
                    cardinal.run(source, parallel=True, workers=2)
                units = 2 if expr.startswith(("map", "filter")) else 1
                self.assertCountEqual(ordinals, [0, 1] * units)

    def test_fold_accumulator_stays_on_caller(self):
        evaluate = cardinal.evaluate
        caller = threading.get_ident()
        seen = []

        def record(node, *args, **kwargs):
            if node[:3] == ("bin", 1, "-"):
                seen.append(threading.get_ident())
            return evaluate(node, *args, **kwargs)

        with patch.object(cardinal, "evaluate", record):
            cardinal.run("func sub(a:int,b:int):int=a - b let x=fold([1,2,3],9,sub)",
                         parallel=True, workers=4)
        self.assertEqual(seen, [caller] * 3)

    def compare_failure(self, source, limit, error_type, line, steps, setup=""):
        expected = None
        for workers in (None, 1, 2, 4):
            world = cardinal.run(setup)
            initial_usage = world.usage.copy()
            with self.subTest(workers=workers), self.assertRaises(error_type) as caught:
                cardinal.resume(world, source, parallel=workers is not None, workers=workers,
                                limits={"steps": limit})
            error = caught.exception
            self.assertIs(type(error), error_type)
            self.assertEqual(error.line, line)
            self.assertEqual(error.attempted_usage["steps"], steps)
            self.assertEqual(world.usage, initial_usage)
            result = (observed(world), str(error), vars(error))
            if workers is None:
                expected = result
            self.assertEqual(result, expected)
        return error

    def test_first_fault_and_prefix(self):
        source = ("func first(x:int):int=1/x\nfunc later(x:int):int=[0][x]\n"
                  "let zero=0\nlet xs=[first(2),first(zero),later(4)]")
        error = self.compare_failure(source, 100, cardinal.ProgramError, 1, 6)
        self.assertIn("division by zero", str(error))
        self.assertEqual(source[error.start:error.end], "/")

    def test_limit_inside_map_element(self):
        source = ("func total(x:int):int=\n sum([x,x])\n"
                  "let xs=map([1,2,3],total)")
        self.compare_failure(source, 6, cardinal.LimitError, 2, 7)


if __name__ == "__main__":
    unittest.main()
