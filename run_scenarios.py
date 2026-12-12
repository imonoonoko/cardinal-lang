"""Run the reference programs against their expected world states."""
from pathlib import Path

if __package__:
    from .cardinal import ProgramError, VerifyError, run
else:
    from cardinal import ProgramError, VerifyError, run


SCENARIOS = ("lightness_costs", "aggregation", "collections", "datatypes", "derived_rules", "parallel_determinism", "pip", "goron", "quest", "stray", "stray_pending", "self_evidence", "unbacked_hold",
             "repromote_quarantined", "material_actor", "threshold_zero",
             "author_quest", "author_unbacked", "view_borrow", "rng_draws", "origin_chain", "branch_quest", "bindings", "procedures", "modules_split",
             "opposed_claims", "retract_fact", "retract_insufficient")


def check(name):
    scenarios = Path(__file__).parent / "scenarios"
    source = (scenarios / f"{name}.cardl").read_text()
    if name in ("unbacked_hold", "threshold_zero"):
        expected = "invalid threshold" if name == "threshold_zero" else "hold is declaration-only"
        try:
            run(source)
        except ProgramError as exc:
            return expected in str(exc)
        return False
    setup = {}
    if name in ("quest", "author_quest", "origin_chain", "modules_split"):
        setup = dict(witnesses={"milla": {"registrar": "milla", "about": ("q1",)}},
                     events={"event42": {"registrar": "event42", "about": ("q1",)}})
    if name in ("pip", "self_evidence", "author_unbacked"):
        setup = dict(witnesses={"zoe": {"registrar": "zoe", "about": ("c1",)}})
    if name == "lightness_costs":
        world = run(source)
        return (world.usage == dict(steps=20, author=0, evidence=0)
                and world.proposals["materials"].value == ["ore", "salt"]
                and [entry["draw"] for entry in world.rng_log] == [1, 2]
                and not world.errors)
    if name == "parallel_determinism":
        world = run(source)
        return (world.tick_count == 2 and not world.errors
                and world.proposals["doubled"].value == [2, 4, 6]
                and world.proposals["reachable"].value is True
                and world.proposals["draws"].value == [4456085495900499605, 2949826092126892291]
                and [e["message"] for e in world.log if "message" in e] == ["first", "second", "later"])
    if name == "derived_rules":
        world = run(source)
        return (world.proposals["before"].value == ["ore"] and
                world.proposals["after"].value == ["metal"] and not world.facts)
    if name == "datatypes":
        claim = {"ctor": "Deliver", "fields": {"item": "wheat", "dest": "mill"}}
        witnesses = {w: {"registrar": w, "about": ["quest"], "claim": claim} for w in ("milla", "zoe")}
        world = run(source, witnesses=witnesses)
        return (world.facts == {"quest": "task"} and world.proposals["destination"].value == "mill"
                and not world.errors)
    if name == "aggregation":
        setup = dict(witnesses={w: {"registrar": w, "about": ("stock",)} for w in ("sam", "zoe")})
    if name == "bindings":
        setup = dict(witnesses={"farmer": {"registrar": "farmer", "about": ["crop"]}})
    if name == "procedures":
        setup = dict(witnesses={"smith": {"registrar": "smith", "about": ["blades"]}, "milla": {"registrar": "milla", "about": ("rumor",)}, "zoe": {"registrar": "zoe", "about": ("rumor", "blades")}})
    if name in ("stray", "stray_pending"):
        setup = dict(witnesses={"ren": {"registrar": "ren", "about": ("y1",)}},
                     events={"salvage-log": {"registrar": "salvage-log", "about": ("y1",)}})
    if name == "repromote_quarantined":
        setup = dict(witnesses={"sam": {"registrar": "sam", "about": ("c1",)}, "zoe": {"registrar": "zoe", "about": ("c1",)}})
    if name == "modules_split":
        modules = {"village_law": (scenarios / "village_law.cardl").read_text()}
        split = run(source, modules=modules, **setup)
        single = run((scenarios / "modules_single.cardl").read_text(), **setup)

        def proposals(world):
            return {pid: (p.status, p.value, p.evidence) for pid, p in world.proposals.items()}

        return (split.facts == single.facts == {"q1": 'quest("deliver wheat")'}
                and proposals(split) == proposals(single)
                and split.proposals["q1"].status == "promoted"
                and split.proposals["q1"].evidence == ("event42", "milla")
                and split.inventory == single.inventory == {("tom", "wheat"): 2}
                and split.errors == single.errors == [])
    if name == "branch_quest":
        for starting_stock, evidence in (("", "milla"), ("setup { hold tom wheat x1 }\n", "farmer")):
            world = run(starting_stock + source, witnesses={"farmer": {"registrar": "farmer", "about": ["q1"]}, "milla": {"registrar": "milla", "about": ("q1",)}, "zoe": {"registrar": "zoe", "about": ("q1",)}})
            if (world.facts != {"q1": 'quest("deliver wheat")'}
                    or world.proposals["q1"].status != "promoted"
                    or world.proposals["q1"].evidence != (evidence, "zoe") or world.errors):
                return False
        return True
    if name in ("opposed_claims", "retract_fact", "retract_insufficient"):
        witnesses = {w: {"direction": "refutes" if w in ("e", "zoe") else "supports", "registrar": w, "about": ("c2" if w in ("c", "d") else "c1",)} for w in ("a", "b", "c", "d", "e", "zoe")}
        world = run(source, witnesses=witnesses)
        errors = [error.code for error in world.errors]
        if name == "retract_fact":
            return not errors and not world.facts and world.proposals["c1"].status == "retracted"
        if name == "opposed_claims":
            return (errors == ["contradiction:"] and set(world.facts) == {"c1"}
                    and world.proposals["c2"].status == "quarantined")
        return (errors == ["below-threshold:"] and set(world.facts) == {"c1"}
                and world.proposals["c1"].status == "promoted")
    world = run(source, **setup)
    if name == "aggregation":
        return (world.proposals["stock"].value == 2 and world.proposals["stock"].status == "promoted"
                and world.facts == {"stock": "total"} and not world.errors)
    if name == "collections":
        return world.proposals["numbers"].value == [1, 4, 9] and not world.errors
    if name == "procedures":
        return (world.facts == {"blades": "stock", "rumor": "seed"}
                and world.proposals["blades"].value == 2
                and world.proposals["rumor"].value == "the smith has returned"
                and world.inventory == {("goron", "ore"): 0, ("goron", "blade"): 2}
                and not world.errors)
    if name == "bindings":
        return (world.facts == {"crop": "stock"} and world.proposals["crop"].value == 1
                and world.proposals["crop"].status == "promoted" and not world.errors)
    if name == "view_borrow":
        return (world.proposals["c1"].value == 31
                and world.proposals["c2"].value == "held by goron (declared at line 1)"
                and world.inventory["goron", "mithril-ore"] == 3 and not world.errors)
    if name == "rng_draws":
        values = [world.proposals[pid].value for pid in ("r1", "r2", "r3")]
        return ([(e["seed"], e["draw"]) for e in world.rng_log] == [(7, 1), (7, 2), (8, 1)]
                and values == [e["value"] for e in world.rng_log]
                and values[0] != values[1] and values[2] != values[0] and not world.errors)
    if name == "origin_chain":
        origin = world.proposals["o1"].value
        return (world.proposals["q1"].status == "promoted"
                and "generated by tom via provider mock" in origin
                and "status: promoted" in origin and "event42" in origin and "milla" in origin
                and not world.errors)
    if name == "author_quest":
        proposal = world.proposals["q1"]
        return (proposal.status == "promoted"
                and world.facts["q1"] == 'quest("deliver wheat")'
                and proposal.generated and proposal.provider == "mock"
                and any(entry.get("narration") == "a village in need" for entry in world.log)
                and not world.errors)
    if name == "author_unbacked":
        proposal = world.proposals["c1"]
        return (proposal.status == "quarantined" and "c1" not in world.facts
                and [str(e) for e in world.errors] == ["missing-evidence: c1"]
                and proposal.generated)
    if name == "repromote_quarantined":
        return (world.proposals["c1"].status == "quarantined"
                and "c1" not in world.facts
                and [e.code for e in world.errors] == ["missing-evidence:", "invalid-state:"]
                and any(entry.get("message") == "continued" for entry in world.log))
    if name == "material_actor":
        return (world.proposals["c1"].status == "quarantined"
                and world.errors == [VerifyError("missing-evidence:", "c1", "ore")]
                and world.proposals["c2"].status == "promoted" and "c2" in world.facts)
    if name == "self_evidence":
        return (world.proposals["c1"].status == "quarantined"
                and "c1" not in world.facts
                and [str(e) for e in world.errors] == ["missing-evidence: line1"])
    if name == "pip":
        return (world.proposals["c1"].status == "quarantined"
                and "c1" not in world.facts
                and [str(e) for e in world.errors] == ["missing-evidence: c1"])
    if name == "goron":
        return (world.inventory["goron", "mithril-ore"] == 0
                and world.inventory["goron", "mithril-blade"] == 1)
    if name == "stray":
        return (world.facts.get("y1") == 'entity("wisp")'
                and world.proposals["y1"].status == "promoted"
                and world.proposals["y1"].evidence == ("ren", "salvage-log")
                and not world.errors)
    if name == "stray_pending":
        error = VerifyError("below-threshold:", "y1", "count=1 < threshold=2")
        return (world.proposals["y1"].status == "quarantined"
                and "y1" not in world.facts
                and world.errors == [error]
                and world.proposals["y1"].reasons[-1:] == [str(error)])
    return (world.facts.get("q1") == 'quest("deliver wheat")'
            and world.proposals["q1"].evidence == ("event42", "milla"))


if __name__ == "__main__":
    failed = False
    for scenario in SCENARIOS:
        try:
            ok = check(scenario)
            print(f"{'PASS' if ok else 'FAIL'} {scenario}")
        except Exception as exc:
            ok = False
            print(f"FAIL {scenario}: {exc}")
        failed |= not ok
    try:
        run('propose entity("wisp") by system as y1\ndelete y1')
    except ProgramError as exc:
        ok = "unknown statement: delete y1" in str(exc)
    else:
        ok = False
    print(f"{'PASS' if ok else 'FAIL'} delete syntax rejected")
    failed |= not ok
    raise SystemExit(int(failed))
