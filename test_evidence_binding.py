"""S1 regression checks: evidence must be bound to the proposition it supports.

Covers BRIEF_S1.md section 5 conditions 1-3: probes P1-P6, P8, P9,
the normal bound path, expression binding, and the registry invariants
of section 2 (no reuse across targets, host registry never mutated).
"""
import copy
import unittest

import persistence

from cardinal import ProgramError, run

CLAIM = 'propose claim("dragon-slain-by-pip") by pip as c1'
PROMOTE2 = "promote c1 when evidence >= 2 with witness(a), witness(b)"


def bound(*ids, **extra):
    entry = {"about": tuple(ids)}
    entry.update(extra)
    return entry


def codes(world, pid="c1"):
    return [e.code for e in world.errors if e.proposal == pid]


class RegistrarTests(unittest.TestCase):
    def test_named_witnesses_and_legacy_registration(self):
        source = ('propose 1 by ren as c1\n'
                  'promote c1 when evidence >= 2 with witness(mina), witness(umi)')
        for metadata, status in (({"registrar": "ren"}, "quarantined"), 
                                 ({"registrar": "clerk"}, "quarantined")):
            with self.subTest(metadata=metadata):
                world = run(source, witnesses={name: bound("c1", **metadata)
                                               for name in ("mina", "umi")})
                self.assertEqual(world.proposals["c1"].status, status)
                self.assertEqual(codes(world), ["self-evidence:"] if metadata["registrar"] == "ren" else ["below-threshold:"])

    def test_backing_and_event_registrars_in_replay(self):
        source = ('propose 1 by ren as c1\n'
                  'promote c1 when evidence >= 2 with log_ref(#ev), witness(mina)\n'
                  'amend patch layer L1 by ren origin ai with backing(doc), witness(umi) { log "trial" }')
        patch = bound("patch", registrar="umi", expression='{ log "trial" }')
        inputs = dict(events={"ev": bound("c1", registrar="ren")},
                      witnesses={"mina": bound("c1", registrar="clerk"), "umi": patch},
                      backing={"doc": dict(patch, source="archivist", registrar="ren")})
        direct = run(source, **inputs)
        self.assertEqual(direct.proposals["c1"].status, "quarantined")
        self.assertEqual(direct.patches["patch"].status, "quarantined")
        self.assertTrue(any("self-evidence:" in reason for reason in direct.patches["patch"].reasons))
        recorded, log = persistence.run_with_replay(source, **inputs)
        restored = persistence.deserialize_replay_log(persistence.serialize_replay_log(log))
        segment = restored["segments"][0]
        for kind, name in (("events", "ev"), ("witnesses", "mina"), ("backing", "doc")):
            self.assertEqual(segment[kind][name]["registrar"], inputs[kind][name]["registrar"])
        for world in (recorded, persistence.replay_world(restored)):
            self.assertEqual(persistence.world_hash(world), persistence.world_hash(direct))


def missing_registrar(source, **inputs):
    try:
        run(source, **inputs)
    except ProgramError as error:
        assert str(error).startswith("missing-registrar:"), error
        assert not error.world.facts
    else:
        raise AssertionError("legacy registration accepted")


def test():
    # V10 rejects legacy registrations at input. A registered but unbound
    # witness must still be rejected at the evidence gate (P1).
    missing_registrar(CLAIM + "\n" + PROMOTE2, witnesses=("a", "b"))
    unbound = {name: bound(registrar=name) for name in ("a", "b")}
    world = run(CLAIM + "\n" + PROMOTE2, witnesses=unbound)
    assert world.proposals["c1"].status == "quarantined", world.proposals["c1"].status
    assert codes(world) == ["unbound-evidence:"], codes(world)
    assert "no-binding" in world.errors[0].detail
    assert not world.facts
    print("PASS P1 missing registrar rejected; empty about is unbound-evidence")

    # Normal case: witnesses bound to c1 promote and create the fact.
    world = run(CLAIM + "\n" + PROMOTE2,
                witnesses={"a": bound("c1", registrar="a"), "b": bound("c1", registrar="b")})
    assert world.proposals["c1"].status == "promoted"
    assert world.facts["c1"] == 'claim("dragon-slain-by-pip")'
    print("PASS bound witnesses promote")

    # Expression binding: exact canonical expression promotes, mismatch does not.
    expr = 'claim("dragon-slain-by-pip")'
    world = run(CLAIM + "\n" + PROMOTE2,
                witnesses={name: bound("c1", registrar=name, expression=expr, claim=expr)
                           for name in ("a", "b")})
    assert world.proposals["c1"].status == "promoted"
    world = run(CLAIM + "\n" + PROMOTE2,
                witnesses={"a": bound("c1", registrar="a", expression='claim("other")', claim=expr),
                           "b": bound("c1", registrar="b")})
    assert world.proposals["c1"].status == "quarantined"
    assert codes(world) == ["unbound-evidence:"]
    assert "expression-mismatch" in world.errors[0].detail
    assert not world.facts
    print("PASS expression binding match/mismatch")

    # P2: the proposer's own witness testimony is self-evidence.
    src = 'propose claim("x") by pip as c1\npromote c1 when evidence >= 2 with witness(pip), witness(a)'
    world = run(src, witnesses={"pip": bound("c1", registrar="clerk"), "a": bound("c1", registrar="a")})
    assert world.proposals["c1"].status == "quarantined"
    assert codes(world) == ["self-evidence:"], codes(world)
    assert not world.facts
    print("PASS P2 proposer witness is self-evidence")

    # Backing resolved to the proposer is self-evidence; bound backing works.
    src = 'propose claim("x") by pip as c1\npromote c1 when evidence >= 2 with backing(foo), witness(a)'
    world = run(src, witnesses={"a": bound("c1", registrar="a")},
                backing={"foo": bound("c1", registrar="archivist", source="pip")})
    assert codes(world) == ["self-evidence:"], codes(world)
    world = run(src, witnesses={"a": bound("c1", registrar="a")},
                backing={"foo": bound("c1", registrar="archivist", source="src1")})
    assert world.proposals["c1"].status == "promoted"
    print("PASS backing self-evidence rejected, bound backing promotes")

    # P5/P6: distinguish missing registrars from missing target bindings.
    missing_registrar(src, witnesses={"a": bound("c1", registrar="a")}, backing={"foo": "src1"})
    world = run(src, witnesses={"a": bound("c1", registrar="a")},
                backing={"foo": bound(registrar="src1", source="src1")})
    assert codes(world) == ["unbound-evidence:"], codes(world)
    src = 'propose claim("x") by pip as c1\npromote c1 when evidence >= 2 with log_ref(#ev), witness(a)'
    missing_registrar(src, witnesses={"a": bound("c1", registrar="a")}, events=("ev",))
    world = run(src, witnesses={"a": bound("c1", registrar="a")}, events={"ev": bound(registrar="ev")})
    assert codes(world) == ["unbound-evidence:"], codes(world)
    world = run(src, witnesses={"a": bound("c1", registrar="a")}, events={"ev": bound("c1", registrar="ev")})
    assert world.proposals["c1"].status == "promoted"
    print("PASS P5/P6 legacy and unbound backing/events rejected, bound log_ref promotes")

    # P3: a registration bound only to c1 cannot promote c2 (wrong-subject);
    # a registration explicitly bound to both targets may serve both.
    two = ('propose claim("king-alive") by pip as c1\npropose claim("king-dead") by pip as c2\n'
           "promote c1 when evidence >= 2 with witness(a), witness(b)\n"
           "promote c2 when evidence >= 2 with witness(a), witness(b)")
    world = run(two, witnesses={"a": bound("c1", registrar="a"), "b": bound("c1", registrar="b")})
    assert world.proposals["c1"].status == "promoted"
    assert world.proposals["c2"].status == "quarantined"
    assert codes(world, "c2") == ["unbound-evidence:"]
    assert "wrong-subject" in [e.detail for e in world.errors if e.proposal == "c2"][0]
    assert "c2" not in world.facts
    world = run(two, witnesses={"a": bound("c1", "c2", registrar="a"), "b": bound("c1", "c2", registrar="b")})
    assert world.proposals["c2"].status == "promoted"
    print("PASS P3 reuse across targets rejected unless explicitly bound to both")

    # P8: the amend L1 gate applies the same binding and self-evidence rules.
    amend = 'amend p1 layer L1 by pip origin ai with witness(a), witness(b) {\nlog "trial"\n}'
    missing_registrar(amend, witnesses=("a", "b"))
    world = run(amend, witnesses=unbound)
    assert world.patches["p1"].status == "quarantined"
    assert any("unbound-evidence:" in r for r in world.patches["p1"].reasons), world.patches["p1"].reasons
    amend_self = 'amend p1 layer L1 by pip origin ai with witness(pip), witness(a) {\nlog "trial"\n}'
    trial = '{ log "trial" }'
    world = run(amend_self, witnesses={"pip": bound("p1", registrar="clerk", expression=trial),
                                       "a": bound("p1", registrar="a", expression=trial)})
    assert world.patches["p1"].status == "quarantined"
    assert any("self-evidence:" in r for r in world.patches["p1"].reasons), world.patches["p1"].reasons
    world = run(amend, witnesses={name: bound("p1", registrar=name, expression=trial)
                                  for name in ("a", "b")})
    assert world.patches["p1"].status != "quarantined" or not any(
        "evidence" in r for r in world.patches["p1"].reasons), world.patches["p1"].reasons
    print("PASS P8 amend gate enforces binding and self-evidence")

    # P4: only an exact existence claim about the proposer's material counts.
    setup = 'setup {\n    hold pip sword x1\n}\n'
    src = "gate threshold 1 " + setup + 'propose claim("sword exists") by pip as c1\npromote c1 when evidence >= 1 with material(sword)'
    world = run(src)
    assert world.proposals["c1"].status == "promoted"
    unrelated = run(src.replace("sword exists", "armed with sword"))
    assert unrelated.proposals["c1"].status == "quarantined"
    assert codes(unrelated) == ["below-threshold:"]
    src = "gate threshold 1 " + setup + 'propose claim("sword exists") by goron as c1\npromote c1 when evidence >= 1 with material(sword)'
    world = run(src)
    assert world.proposals["c1"].status == "quarantined"
    assert codes(world) == ["missing-evidence:"], codes(world)
    print("PASS P4 material stays bound to the proposer's inventory")

    # P9 (kept): the same source across kinds counts once (duplicate-evidence:).
    src = ('propose claim("x") by pip as c1\n'
           "promote c1 when evidence >= 2 with backing(foo), witness(src1)")
    world = run(src, witnesses={"src1": bound("c1", registrar="src1")},
                backing={"foo": bound("c1", registrar="archivist", source="src1")})
    assert world.proposals["c1"].status == "quarantined"
    assert codes(world) == ["duplicate-evidence:"], codes(world)
    print("PASS P9 cross-kind duplicate still rejected")

    # Invariant: run() never mutates the host-supplied registry objects.
    witnesses = {"a": {"registrar": "a", "about": ("c1",)}, "b": {"registrar": "b", "about": ("c1",)}}
    backing = {"foo": bound("c1", registrar="archivist", source="src1")}
    snapshot = copy.deepcopy((witnesses, backing))
    run(CLAIM + "\n" + PROMOTE2, witnesses=witnesses, backing=backing)
    assert (witnesses, backing) == snapshot
    print("PASS host registry is not mutated by execution")


if __name__ == "__main__":
    test()
    unittest.main()
