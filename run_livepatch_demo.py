"""Exercise amend blocks and both outcomes of the live regression gate."""
from pathlib import Path

from repl import split_statements

from cardinal import ProgramError, run
from livepatch import apply_live_patch, rollback_patch


def scenario(name):
    return (Path(__file__).parent / "scenarios" / f"{name}.cardl").read_text()


def check_block(name):
    world = run(scenario(name))
    patch = world.patches["p1"]
    if name == "patch_ok":
        return (patch.status == "promoted"
                and world.inventory["goron", "mithril-ore"] == 0
                and world.inventory["goron", "mithril-blade"] == 1)
    if name == "patch_bad":
        return (patch.status == "quarantined" and not world.inventory
                and world.patch_log[-1]["reasons"] == patch.reasons
                and any("lacks mithril-ore" in reason for reason in patch.reasons))
    return (patch.status == "quarantined"
            and any(reason.startswith("layer-violation:") for reason in patch.reasons)
            and all(entry.get("message") != "x" for entry in world.log))


def check_promotion():
    result = apply_live_patch(scenario("goron"), split_statements(scenario("patch_ok"))[-1])
    return (result.status == "promoted" and result.patch_id == "p1"
            and result.world.inventory["goron", "mithril-blade"] == 2)


def check_rollback():
    program = scenario("goron")
    baseline = run(program)
    result = apply_live_patch(program, split_statements(scenario("patch_ok"))[-1], regression=lambda candidate, base: False)
    return (result.status == "quarantined" and result.patch_id == "p1"
            and "regression-failure" in result.reasons and result.world.inventory == baseline.inventory
            and result.world.facts == baseline.facts and result.world.proposals == baseline.proposals
            and result.world.patch_log[-1] == dict(id="p1", layer="L2", actor="gm", origin="user",
                                                   status="quarantined", reasons=result.reasons))


def check_namespace(layer):
    source = f'amend p1 layer {layer} by gm origin user {{ propose claim("shadow") by eve as c1 }}'
    result = apply_live_patch(scenario("goron"), source)
    if layer == "L3":
        return (result.status == "quarantined" and result.reasons[0].startswith("insufficient-layer:")
                and "c1" not in result.world.proposals)
    return result.status == "quarantined" and "regression-failure" in result.reasons


def check_evidence():
    header = "amend p1 layer L1 by gm origin user"
    body = ' { log "law" }'
    missing = apply_live_patch("", header + body)
    valid = apply_live_patch("", header + " with witness(milla), log_ref(#event42)" + body,
                             witnesses={"milla": {"about": ("p1",), "expression": body.strip()}},
                             events={"event42": {"about": ("p1",), "expression": body.strip()}})
    return (missing.status == "quarantined" and any("missing-evidence:" in r for r in missing.reasons)
            and valid.status == "promoted")


def check_rollback_api():
    base = run(scenario("goron"))
    result = apply_live_patch(scenario("goron"), split_statements(scenario("patch_ok"))[-1])
    restored = rollback_patch(result.world, "p1")
    try:
        rollback_patch(restored, "p1")
    except ProgramError:
        return (restored.inventory == base.inventory and restored.facts == base.facts
                and restored.patches["p1"].status == "rolled-back")
    return False


if __name__ == "__main__":
    cases = [(name, check_block, (name,)) for name in ("patch_ok", "patch_bad", "patch_l0")]
    cases.extend([("live promotion", check_promotion, ()), ("live rollback", check_rollback, ()),
                  ("candidate regression", check_namespace, ("L2",)), ("L1 evidence gate", check_evidence, ()),
                  ("L3 light procedure", check_namespace, ("L3",)), ("rollback api", check_rollback_api, ())])
    failed = False
    for label, check, args in cases:
        try:
            ok = check(*args)
            print(f"{'PASS' if ok else 'FAIL'} {label}")
        except Exception as exc:
            ok = False
            print(f"FAIL {label}: {exc}")
        failed |= not ok
    raise SystemExit(int(failed))
