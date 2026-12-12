import copy
import unittest

import cardinal as c


class TransactionBoundary(unittest.TestCase):
    def test_fault_restores_entire_world_and_reports_location(self):
        for tail in ('let z=0 let x=10/z', 'repeat 3 as i { let x=10/(i - 1) }',
                     'let xs=[1,2] let x=xs[5]'):
            world = c.run('propose 7 by a as old')
            expected = copy.deepcopy(world)
            with self.subTest(tail=tail), self.assertRaises(c.ProgramError) as caught:
                c.resume(world, 'propose 1 by a as new ' + tail)
            self.assertIs(caught.exception.world, world)
            self.assertEqual(world.errors[-1].code, 'runtime-fault:')
            expected.errors = world.errors.copy()
            self.assertEqual(world, expected)

    def test_aborted_run_exposes_initial_world_and_fault(self):
        with self.assertRaises(c.ProgramError) as caught:
            c.run('log "partial" let z=0 let n=1/z')
        self.assertFalse(caught.exception.world.log)
        self.assertEqual(caught.exception.world.errors[-1].code, 'runtime-fault:')

    def test_h05_observation_only(self):
        prefix = 'setup { hold a ore x3 } propose true by a as p '
        for guard in ('if status of p == "proposed"', 'if status of p == "promoted"',
                      'let s=status of p if s == "proposed"',
                      'if proposal("true","a","proposed")',
                      'rule actors "" { actors(a) :- proposal(_,a,"proposed") } if actors("a")',
                      'repeat len(listof proposal)'):
            with self.subTest(guard=guard), self.assertRaisesRegex(c.TypeError, 'proposal-condition'):
                c.run(prefix + guard + ' { transfer ore x2 from a to b }')
        w = c.run(prefix + 'if status of p == "proposed" { log "seen" }')
        self.assertIn("seen", str(w.log[-1]))

    def test_h05_rng_threshold_and_fact(self):
        for effect in ('if status of p == "proposed" { let x=rng(7) }',
                       'promote p when evidence >= len(listof proposal) with witness(x)'):
            with self.assertRaisesRegex(c.TypeError, "proposal-condition"):
                c.run("propose true by a as p " + effect)
        src = ('setup { hold a ore x3 } propose true by a as p '
               'promote p when evidence >= 2 with witness(x), witness(y) '
               'if fact("true") { transfer ore x1 from a to b }')
        self.assertEqual(c.run(src).inventory["b", "ore"], 0)
        wit = {k: dict(registrar=k, about=["p"]) for k in "xy"}
        self.assertEqual(c.run(src, witnesses=wit).inventory["b", "ore"], 1)

    def test_h10_activity_blocks_rollback(self):
        from livepatch import rollback_patch
        witnesses = {x: dict(registrar=x, about=["c1"],
                             direction="supports" if x in "xy" else "refutes") for x in "xyeg"}
        base = c.run('propose claim("king") by a as c1 '
                     'promote c1 when evidence >= 2 with witness(x), witness(y) '
                     'amend p1 layer L3 by gm origin ai { log "patched" }', witnesses=witnesses)
        for activity in ('repeat 5000 as i { log "burn" }',
                         'amend bad layer L1 by gm origin ai { log "bad" }',
                         'retract c1 when evidence >= 2 with witness(e), witness(g)'):
            w = c.resume(copy.deepcopy(base), activity, witnesses=witnesses)
            before = copy.deepcopy(w)
            with self.assertRaisesRegex(c.ProgramError, 'subsequent activity'):
                rollback_patch(w, "p1")
            self.assertEqual(w, before)

    def test_m08_inline_live_parity(self):
        from livepatch import apply_live_patch
        from pathlib import Path
        base = (Path(__file__).parent / "scenarios/goron.cardl").read_text()
        patch = 'amend p1 layer L2 by gm origin user { propose claim("shadow") by eve as c1 }'
        inline = c.run(base + "\n" + patch)
        live = apply_live_patch(base, patch)
        self.assertEqual(inline, live.world)
        self.assertEqual(live.status, "quarantined")
        self.assertIn("regression-failure", live.reasons)
        self.assertNotIn("c1", inline.proposals)

    def test_l03_dual_record(self):
        for clause in ("", " with witness(w1)"):
            w = c.run("amend p1 layer L1 by gm origin ai" + clause +
                      " { propose true by eve as c1 }", witnesses={"w1": dict(registrar="w1", about=["p1"])})
            self.assertEqual(w.patches["p1"].status, "quarantined")
            self.assertTrue(w.errors)
            self.assertEqual(w.patches["p1"].reasons, list(map(str, w.errors)))

    def test_rollback_chain_preserves_intervening_activity(self):
        from livepatch import rollback_patch
        patch = 'amend p1 layer L3 by gm origin ai { log "patched" }'
        for gap in ('', 'repeat 1 {}'):
            w = c.run(patch + gap + patch.replace("p1", "p2"))
            restored = rollback_patch(w, "p2")
            if gap:
                with self.assertRaisesRegex(c.ProgramError, 'subsequent activity'):
                    rollback_patch(restored, "p1")
            else:
                self.assertFalse(rollback_patch(restored, "p1").snapshots)

    def test_live_veto_keeps_cost_and_reasons(self):
        from livepatch import apply_live_patch
        result = apply_live_patch('log "base"', 'amend p layer L2 by gm origin ai { log "trial" }',
                                  regression=lambda *_: False)
        self.assertEqual(result.world.patches["p"].reasons, ["regression-failure"])
        self.assertEqual(result.world.errors[-1].detail, "regression-failure")
        self.assertGreaterEqual(result.world.usage["steps"], 3)


class ResourceBudget(unittest.TestCase):
    def test_h03_empty_nested_repeat_charged(self):
        src = 'repeat 100000 as i { repeat 0 as j { log "x" } }'
        self.assertEqual(c.run(src).usage["steps"], 100000)
        with self.assertRaises(c.LimitError):
            c.run(src, limits={"steps": 99999})
        with self.assertRaises(c.LimitError):
            c.run('repeat 100000 as i { log "x" }')

    def test_h04_huge_seed_language_fault(self):
        src = "let s0=999999999 " + " ".join(f"let s{i}=s{i-1}*s{i-1}" for i in range(1, 10))
        with self.assertRaisesRegex(c.ProgramError, "integer-too-large") as fault:
            c.run(src + " propose rng(s9) by a as p")
        self.assertEqual(fault.exception.world.errors[-1].code, "runtime-fault:")
        self.assertGreater(fault.exception.attempted_usage["steps"], 10000)
        self.assertEqual(c.run("let n=rng(18446744073709551616)").usage["steps"], 3)

    def test_python_exception_boundary(self):
        with self.assertRaises(c.ProgramError):
            c.run('log "x"', grants=[[]])
        with self.assertRaises(c.ProgramError) as fault:
            c.run('log "x"', parallel=True, workers=0)
        self.assertEqual(fault.exception.world.errors[-1].code, 'runtime-fault:')

    def test_h09_failed_amends_pay(self):
        def patch(i):
            return (f'amend p{i} layer L2 by gm origin ai {{ repeat 20000 as i {{ log "x" }} '
                    f'propose true by gm as q{i} promote q{i} when evidence >= 2 with witness(a) }}')
        w = c.run(patch(0))
        self.assertEqual(w.patches["p0"].status, "quarantined")
        self.assertGreaterEqual(w.usage["steps"], 40003)
        with self.assertRaises(c.LimitError) as fault:
            c.run(" ".join(map(patch, range(10))))
        self.assertGreater(fault.exception.attempted_usage["steps"], 100000)

    def test_m07_string_result_length(self):
        self.assertEqual(c.run('let s="ab"+"文"').usage["steps"], 4)
        with self.assertRaises(c.LimitError):
            c.run('let s0="x" ' + ' '.join(f'let s{i}=s{i-1}+s{i-1}' for i in range(1, 25)))

    def test_g3_world_copy_scales(self):
        patch = 'amend p layer L3 by gm origin ai { log "trial" }'
        costs = []
        for n in (1, 5000):
            w = c.run(f'repeat {n} {{ log "x" }}')
            start = w.usage["steps"]
            c.resume(w, patch)
            costs.append(w.usage["steps"] - start)
        self.assertGreater(costs[1] - costs[0], 4900)
        w = c.run('repeat 5000 { log "x" }')
        with self.assertRaises(c.LimitError):
            c.resume(w, " ".join(f'amend p{i} layer L2 by gm origin ai {{ propose true by gm as q{i} }}'
                                 for i in range(20)))


class EconomicReview(unittest.TestCase):
    def test_m05_quantities(self):
        import persistence as p
        for tail, expected in [
            ("source ore budget 10 draw ore x1 from source by a", [("hold", 100), ("source", 1)]),
            ("discard ore x1 by a", [("hold", 99)]),
            ("transfer ore x1 from a to b transfer ore x1 from b to a", [("hold", 99), ("hold", 1)]),
            ("source ore budget 1 draw ore from source by a discard ore x100 by a", [("source", 1)]),
        ]:
            w = c.run("setup { hold a ore x100 } " + tail)
            lots = w.resource_provenance["a", "ore"]["lots"]
            self.assertEqual([(lot["source"], lot["quantity"]) for lot in lots], expected)
            self.assertEqual(sum(q for _, q in expected), w.inventory["a", "ore"])
            self.assertEqual(p.deserialize_world(p.serialize_world(w)), w)

    def test_m05_legacy_snapshot(self):
        import json
        import persistence as p
        w = c.run('setup { hold a ore x3 } amend p layer L3 by gm origin ai { log "x" }')
        doc = json.loads(p.serialize_world(w))
        for state in (doc["world"], doc["world"]["snapshots"]["p"]):
            del state["resource_provenance"][0][2]["lots"]
        restored = p.deserialize_world(json.dumps(doc))
        for records in (restored.resource_provenance, restored.snapshots["p"]["resource_provenance"]):
            self.assertEqual(records["a", "ore"]["lots"], [
                dict(source="legacy", quantity=3, last_record=dict(source="hold", line=1))])
        self.assertEqual(p.deserialize_world(p.serialize_world(restored)), restored)
        restored.resource_provenance["a", "ore"]["lots"][0]["quantity"] = 4
        with self.assertRaisesRegex(ValueError, "quantity"):
            p.deserialize_world(p.serialize_world(restored))

    def test_m06_mint_and_cycle(self):
        mint = "recipe mint consumes ore produces gem x1000000 setup { hold a ore x1 } forge mint by a"
        cycle = ("recipe ab consumes ore produces gem x10 recipe ba consumes gem produces ore x10 "
                 "setup { hold a ore x1 } " + "forge ab by a forge ba by a " * 2)
        for src in (mint, cycle, "worth ore = 1 worth gem = 1 " + mint):
            with self.assertRaisesRegex(c.TypeError, "conservation-violation"):
                c.run(src)
        self.assertEqual(c.run("worth ore = 1000000 worth gem = 1 " + mint).inventory["a", "gem"], 1000000)


class DocumentedBehavior(unittest.TestCase):
    def test_h11_host_trust(self):
        w = c.run('setup { hold a ore x3 } propose claim("king") by a as c1')
        w.facts["forged"] = 'claim("god")'
        w.proposals["c1"].status = "promoted"
        w.inventory["a", "ore"] = 10**6
        w.usage = dict.fromkeys(w.usage, 0)
        c.resume(w, 'transfer ore x999999 from a to b if status of c1 == "promoted" { log "seen" }')
        self.assertEqual(w.facts["forged"], 'claim("god")')
        self.assertEqual(w.inventory["b", "ore"], 999999)
        self.assertEqual(w.log[-1]["message"], "seen")
        self.assertFalse(w.errors)

    def test_d01_seed_selection(self):
        def draw(seed):
            return c.run(f"propose rng({seed}) by pip as r").proposals["r"].value
        self.assertEqual([s for s in range(200) if draw(s) % 100 >= 99], [92, 187])
        self.assertEqual(draw(92), draw(92))

    def test_l01_redeclarations(self):
        for law in ("source gem budget ", "worth gem = "):
            with self.assertRaisesRegex(c.TypeError, "duplicate-"):
                c.run(law + "5 " + law + "100")
            w = c.run(law + "5" + (" draw gem x5 from source by pip" if law.startswith("source") else ""))
            before = copy.deepcopy(w)
            with self.assertRaisesRegex(c.TypeError, "declaration-in-amend"):
                c.resume(w, law + "100")
            self.assertEqual(w, before)

    def test_l01_l02_bound_amend(self):
        for body, reason in [("{ source gem budget 100 }", "duplicate-source"),
                             ("{ setup { hold pip gem x5 } }", "hold-in-amend")]:
            witnesses = {k: dict(registrar=k, about=["p1"], expression=body) for k in ("ann", "bob")}
            patch = "amend p1 layer L1 by pip origin ai with witness(ann), witness(bob) " + body
            if reason == "duplicate-source":
                w = c.run("source gem budget 5 draw gem x5 from source by pip")
                c.resume(w, patch, witnesses=witnesses)
                self.assertEqual(w.sources["gem"], dict(budget=5, drawn=5))
                self.assertEqual(w.inventory["pip", "gem"], 5)
            else:
                w = c.run(patch, witnesses=witnesses)
                self.assertFalse(w.inventory)
            self.assertEqual(w.patches["p1"].status, "quarantined")
            self.assertIn(reason, w.patches["p1"].reasons[0])

    def test_l04_dynamic_floor(self):
        src = 'propose true by pip as c1 promote c1 when evidence >= 1 - 1 with witness(w1)'
        witnesses = {"w1": dict(registrar="w1", about=["c1"])}
        w = c.run(src, witnesses=witnesses)
        self.assertEqual(w.proposals["c1"].status, "quarantined")
        self.assertEqual(w.log[-1]["threshold"], 2)
        self.assertIn("c1", c.run("gate threshold 1 " + src, witnesses=witnesses).facts)

    def test_g4_api_order_and_parallel(self):
        import livepatch
        self.assertFalse(hasattr(c, "rollback_patch"))
        self.assertTrue(callable(livepatch.rollback_patch))
        for parallel in (False, True):
            with self.assertRaisesRegex(c.ProgramError, "list-index: 1 outside length 1"):
                c.run('func boom(x:int):int=[0][x] propose map([1,2,3],boom) by gm as q',
                      parallel=parallel, workers=4)
        w = c.run('setup { hold a x x2 hold b x x10 hold c x x1 } '
                  'rule d "desc" { d(n) :- stock(_, _, n) } propose listof d by gm as q')
        self.assertEqual(w.proposals["q"].value, [1, 10, 2])

    def test_g4_verify_details(self):
        wit = {k: dict(registrar=k, about=["q"]) for k in ("x", "y", "gm")}
        for clause, code, detail in [
            ("with witness(nope), witness(alsono)", "missing-evidence:", "nope"),
            ("with witness(gm), witness(x)", "self-evidence:", "gm"),
            ("with witness(x), witness(x)", "duplicate-evidence:", "x"),
            (">= 3 with witness(x), witness(y)", "below-threshold:", "count=2 < threshold=3"),
        ]:
            w = c.run("propose 1 by gm as q promote q when evidence " + clause, witnesses=wit)
            self.assertEqual(w.proposals["q"].status, "quarantined")
            self.assertEqual(w.errors, [c.VerifyError(code, "q", detail)])
