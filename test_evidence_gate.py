"""Regression checks for review findings F1 and F2."""
from cardinal import ProgramError, VerifyError, run

claim = 'propose claim("ore exists") by pip as c1'
internal = ('log "hello"\n' + claim +
            '\npromote c1 when evidence with log_ref(#line1), witness(sam)')
hold = "hold goron ore x1"
setup = f"setup {{\n    {hold}\n}}"


def rejects(source, message):
    try:
        run(source)
    except ProgramError as exc:
        assert message in str(exc), str(exc)
    else:
        raise AssertionError(f"accepted invalid program: {source}")


def test():
    for events in ([], ["line1"]):
        world = run(internal, witnesses={"sam": dict(registrar="sam", about=["c1"])},
                    events={e: dict(registrar="archive", about=["c1"]) for e in events})
        assert world.errors == [VerifyError("missing-evidence:", "c1", "line1")]
        assert world.proposals["c1"].status == "quarantined"
        assert not world.facts
        print(f"PASS internal log reference rejected with events={events}")

    for label, source, message in (
        ("bare hold", hold, "hold is declaration-only"),
        ("hold after proposal", claim + "\n" + hold, "hold is declaration-only"),
        ("non-hold inside setup", 'setup {\nlog "hello"\n}', "only hold"),
        ("late setup", claim + "\n" + setup, "setup must be first"),
        ("unterminated setup", "setup {\n" + hold, "unterminated setup"),
    ):
        rejects(source, message)
        print(f"PASS {label} rejected")

    world = run("worth ore = 1 worth blade = 1 recipe make-blade consumes ore produces blade " + setup + "\nforge make-blade by goron")
    assert world.inventory["goron", "ore"] == 0 and world.inventory["goron", "blade"] == 1
    assert world.log[:-1] == [{"line": 2, "statement": hold}]
    print("PASS setup inventory transformed and declaration logged")

    world = run(claim + "\npromote c1 when evidence with witness(sam), log_ref(#event42)",
                witnesses={"sam": {"registrar": "sam", "about": ("c1",)}}, events={"event42": {"registrar": "event42", "about": ("c1",)}})
    assert world.proposals["c1"].status == "promoted"
    assert world.facts["c1"] == 'claim("ore exists")'
    print("PASS host event supports promotion")

    patch = 'amend p layer L2 by gm origin user {\nlog "trial"\n' + setup + '\n}'
    world = run(patch)
    assert world.patches["p"].status == "quarantined"
    assert "hold-in-amend:" in world.patches["p"].reasons[0]
    assert not world.inventory and len(world.log) == 1
    print("PASS late amend setup quarantined without trial effects")


if __name__ == "__main__":
    test()
