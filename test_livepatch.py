"""Exercise live gates, continuations, and promotion history.
run_scenarios.py currently runs ten named scenarios plus delete rejection.
"""
from copy import deepcopy
from pathlib import Path

from repl import split_statements

import cardinal
from livepatch import _verify_effects, apply_live_patch, rollback_patch


def scenario(name):
    return (Path(__file__).parent / "scenarios" / f"{name}.cardl").read_text()


def rejects(action, message):
    try:
        action()
    except cardinal.ProgramError as exc:
        assert message in str(exc), str(exc)
    else:
        raise AssertionError(f"expected {message}")


def test():
    program = scenario("goron")
    base = cardinal.run(program)
    ok = split_statements(scenario("patch_ok"))[-1]
    result = apply_live_patch(program, ok)
    world = result.world
    assert result.status == "promoted" and world.inventory["goron", "mithril-blade"] == 2
    assert world.patch_log[-1]["reasons"] == []
    bad = cardinal.run(scenario("patch_bad"))
    assert "lacks mithril-ore" in bad.patch_log[-1]["reasons"][0]
    print("PASS forge effects and patch history")

    shadow = 'amend shadow layer L2 by gm origin ai { propose claim("shadow") by eve as c1 }'
    rejected = apply_live_patch(program, shadow)
    assert rejected.status == "quarantined" and rejected.reasons[0] == "regression-failure"
    assert "repeated proposal c1" in rejected.reasons[1]
    assert rejected.world.inventory == base.inventory and "c1" not in rejected.world.proposals
    assert rejected.world.patches["shadow"].status == "quarantined"
    assert rejected.world.patch_log[-1]["reasons"] == rejected.reasons
    assert rejected.world.errors and rejected.world.usage["steps"] > base.usage["steps"]
    print("PASS candidate regression isolates and records the rejected attempt")

    header = "amend law layer L1 by gm origin user"
    body = ' { log "law" }'
    for clause, reason in (("", "missing-evidence:"), (" with witness(milla)", "below-threshold:"),
                           (" with witness(milla), backing(alias)", "duplicate-evidence:")):
        denied = cardinal.run(header + clause + body, witnesses={"milla": {"registrar": "milla", "about": ("law",), "expression": body.strip()}}, backing={"alias": {"registrar": "milla", "source": "milla", "about": ("law",), "expression": body.strip()}})
        patch = denied.patches["law"]
        assert patch.status == "quarantined" and patch.reasons[0].startswith(reason)
        assert denied.patch_log[-1]["reasons"] == patch.reasons
        assert not patch.evidence_ids and not denied.snapshots
    law = apply_live_patch(program, header + " with witness(milla), log_ref(#event42)" + body,
                           witnesses={"milla": {"registrar": "milla", "about": ("law",), "expression": body.strip()}}, events={"event42": {"registrar": "event42", "about": ("law",), "expression": body.strip()}})
    assert law.status == "promoted"
    assert law.world.patches["law"].evidence_ids == ("event42", "milla")
    for layer in ("L2", "L3"):
        denied = apply_live_patch(program, header.replace("L1", layer) + " with witness(milla)" + body)
        assert denied.status == "quarantined" and denied.reasons == ["missing-evidence: milla"]
    print("PASS evidence thresholds, aliases, and optional declared proofs")

    calls = []
    light = apply_live_patch(program, shadow.replace("L2", "L3"), lambda c, b: calls.append(c))
    assert light.status == "quarantined" and light.reasons[0].startswith("insufficient-layer:") and not calls
    veto = apply_live_patch(program, ok, lambda c, b: False)
    assert veto.status == "quarantined" and veto.reasons == ["regression-failure"]
    print("PASS layer-specific regression")

    second = cardinal.resume(deepcopy(world), 'amend p2 layer L3 by gm origin ai { log "second" }')
    rejects(lambda: rollback_patch(second, "p1"), "rollback order:")
    restored = rollback_patch(rollback_patch(second, "p2"), "p1")
    for field in ("inventory", "proposals", "facts", "errors", "log"):
        assert getattr(restored, field) == getattr(base, field)
    assert restored.patches["p1"].status == "rolled-back" and not restored.snapshots
    assert restored.patch_log[-1] == dict(id="p1", layer="L2", actor="gm", origin="user",
                                          status="rolled-back", reasons=["rollback of p1"])
    assert second.patches["p1"].status == "promoted" and set(second.snapshots) == {"p1", "p2"}
    rejects(lambda: rollback_patch(restored, "p1"), "no active promotion")
    rejects(lambda: rollback_patch(bad, "p1"), "no active promotion")
    rejects(lambda: rollback_patch(world, "unknown"), "unknown patch")
    print("PASS rollback snapshots, history, and LIFO order")

    patch = world.patches["p1"]
    assert _verify_effects(base, world, patch) == []
    broken = deepcopy(world)
    del broken.inventory["goron", "mithril-blade"]
    assert _verify_effects(base, broken, patch) == ["effect-mismatch: goron mithril-blade expected 2 got 0"]
    print("PASS net inventory verification")

    source = ('source silver budget 20 on bell { draw silver x2 from source by tom } '
              'on outer { emit bell tick {} draw silver x1 from source by tom }')
    base_silver = cardinal.run(source)
    header = 'amend pay layer L2 by tom origin user { '
    draw = 'draw silver x1 from source by tom '
    for body, amount in [
        ('repeat 2 as i { ' + draw + '}', 2),
        (draw + 'repeat 2 { ' + draw + '}', 3),
        (draw + 'tick { emit bell }', 3),
        ('tick 2 { emit outer }', 6),
        (draw + 'repeat 0 { ' + draw + '} emit bell', 1),
    ]:
        trial = apply_live_patch(source, header + body + ' }')
        assert trial.status == "promoted", trial.reasons
        candidate = trial.world
        patch = candidate.patches["pay"]
        assert candidate.inventory["tom", "silver"] == amount
        assert _verify_effects(base_silver, candidate, patch, source) == []
        # Promotion alone cannot prove that repeat-only effects were checked.
        broken = deepcopy(candidate)
        del broken.inventory["tom", "silver"]
        assert _verify_effects(base_silver, broken, patch, source) == [
            f"effect-mismatch: tom silver expected {amount} got 0"]
    print("PASS repeat-only, mixed, tick delivery and tampered balances")

    # Resolve the count once at entry, not from either endpoint inventory.
    trial = apply_live_patch(source, header + draw +
        'repeat count(tom, silver) as i { propose i by tom as v[i] tick { emit bell } } }')
    assert trial.status == "promoted", trial.reasons
    assert "v0" in trial.world.proposals and trial.world.inventory["tom", "silver"] == 3
    print("PASS dynamic count and indexed proposal inside amendment")

    assert cardinal.resume(base, scenario("pip")) is base
    assert base.proposals["c1"].status == "quarantined"
    before = deepcopy(base)
    rejects(lambda: cardinal.resume(base, 'propose claim("again") by eve as c1'),
            "repeated proposal c1")
    assert base == before
    print("PASS continuation checks use copies of existing state")


if __name__ == "__main__":
    test()
