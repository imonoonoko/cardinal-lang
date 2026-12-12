"""Executable checks of the interpreter's public behavior."""
from cardinal import ProgramError, run

claim = 'propose claim("ore exists") by pip as c1'
forge = 'forge make-blade by goron'


recipe = "worth ore = 1 worth blade = 1 recipe make-blade consumes ore produces blade "
setup_ore = recipe + "setup {\n    hold goron ore x1\n}"


def promote(proof, **setup):
    return run(f"{claim}\npromote c1 when evidence >= 2 with {proof}", **setup)


def test():
    assert not run(claim).facts
    bound_sam = {"sam": {"registrar": "sam", "about": ("c1",)}}
    duplicate = promote("witness(sam), log_ref(#sam)", witnesses=bound_sam, events=bound_sam)
    assert str(duplicate.errors[0]) == "duplicate-evidence: sam"
    assert duplicate.proposals["c1"].status == "quarantined"
    below = promote("witness(sam)", witnesses=bound_sam)
    assert str(below.errors[0]) == "below-threshold: count=1 < threshold=2"
    missing = promote("backing(c1)")
    assert str(missing.errors[0]) == "missing-evidence: c1"
    assert missing.log[-1]["error"].proposal == "c1"
    for program in (recipe + forge, f"{setup_ore}\n{forge}\n{forge}"):
        try:
            run(program)
        except ProgramError as exc:
            assert "lacks ore" in str(exc)
        else:
            raise AssertionError("forge accepted without material")
    inventory = run(f"gate threshold 1 {setup_ore}\n{forge}").inventory
    assert inventory["goron", "ore"] == 0 and inventory["goron", "blade"] == 1
    p = run(claim + '\nquarantine c1 because "unsupported"').proposals["c1"]
    assert (p.actor, p.line, p.reasons, p.status) == ("pip", 1, ["unsupported"], "quarantined")
    success = promote("witness(sam), backing(c1)", witnesses=bound_sam,
                      backing={"c1": {"source": "ore", "registrar": "ore", "about": ("c1",)}})
    assert success.facts["c1"] == 'claim("ore exists")'
    assert success.proposals["c1"].evidence == ("ore", "sam")
    check_ore = "promote c1 when evidence >= 1 with material(ore)"
    material = run(f"gate threshold 1 {setup_ore}\n{claim}\n{check_ore}")
    assert material.proposals["c1"].status == "quarantined"
    assert [str(error) for error in material.errors] == ["missing-evidence: ore"]
    goron_claim = 'propose claim("ore exists") by goron as c1'
    material = run(f"gate threshold 1 {setup_ore}\n{goron_claim}\n{check_ore}")
    assert material.proposals["c1"].status == "promoted"
    assert material.inventory["goron", "ore"] == 1
    print("PASS interpreter self-tests")


if __name__ == "__main__":
    test()
