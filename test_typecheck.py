"""Static checks and their boundaries with runtime verification."""
from pathlib import Path

from cardinal import TypeError, run, typecheck


def rejects(source, *messages, check=typecheck, exact=False):
    try:
        check(source)
    except TypeError as exc:
        if exact:
            assert str(exc) == messages[0], exc
        else:
            assert all(message in str(exc) for message in messages), exc
    else:
        raise AssertionError(f"accepted {source!r}")
    print(f"PASS {check.__name__} rejected {source.splitlines()[-1]}")


def test():
    forge = "forge make-bar by alice"
    recipe = "worth ore = 1 worth bar = 1 recipe make-bar consumes ore produces bar "
    rejects("forge consumes ore produces bar by alice", "inline-forge:")
    setup = recipe + "setup { hold alice ore x1 } "
    propose = 'propose claim("x") by pip as c1 '
    promote = "promote c1 when evidence >= 2 with witness(sam), witness(zoe) "
    patch = "amend p layer L2 by pip origin user { "
    for check in (typecheck, run):
        rejects(recipe + forge, "unbacked-forge", "lacks ore", check=check)
    rejects(setup + forge.replace("alice", "bob"), "unbacked-forge", "bob lacks ore")
    rejects(setup + forge + " " + forge, "unbacked-forge")
    rejects(propose + "enact c1", "implicit-conversion")

    source = propose + promote + "enact c1"
    world = run(source, witnesses={"sam": {"registrar": "sam", "about": ("c1",)}, "zoe": {"registrar": "zoe", "about": ("c1",)}})
    assert world.log[-1]["enacted"] == "c1" and world.facts["c1"] == 'claim("x")'
    print("PASS enact promoted fact")
    world = run(source)
    error = world.log[-1]["error"]
    assert error.code == "invalid-state:" and error in world.errors
    assert world.proposals["c1"].status == "quarantined"
    assert str(error) in world.proposals["c1"].reasons
    print("PASS enact after failed verification")

    narrate = 'narrate "x"'
    invent = 'invent claim("y") by pip as c1'
    for source in (narrate, invent, "tick { " + narrate + " }"):
        rejects(source, "author-effect-in-runtime")
    author = f"author {{ {narrate} {invent} }} "
    assert typecheck(author)[0].kind == "author"
    world = run(author)
    assert world.proposals["c1"].status == "proposed" and world.proposals["c1"].origin == "author"
    assert not world.facts and not world.errors
    assert world.proposals["c1"].generated is True and world.proposals["c1"].provider == "mock"
    assert [entry["statement"] for entry in world.log] == [narrate, invent]
    print("PASS author block executes through the provider")
    rejects(recipe + "author { " + forge + " }", "author block allows only author effects")

    for body, reason in ((narrate, "author-effect-in-runtime"), ("enact c1", "implicit-conversion"),
                         ("hold pip ore x1", "hold-in-amend:")):
        world = run(propose + patch + 'log "trial" ' + body + " }")
        assert world.patches["p"].status == "quarantined"
        assert reason in world.patches["p"].reasons[0]
        assert all("message" not in entry for entry in world.log)
        print(f"PASS patch quarantined for {reason}")

    rejects(promote.replace("c1", "zz"), "line 1: proposal unavailable: zz", exact=True)
    rejects("propose somerule by pip as c1", "undeclared rule")
    world = run('rule r1 "do the thing" propose r1 by pip as c1 ' + promote, witnesses={"sam": {"registrar": "sam", "about": ("c1",)}, "zoe": {"registrar": "zoe", "about": ("c1",)}})
    assert world.facts["c1"] == "r1" and world.proposals["c1"].status == "promoted"
    print("PASS declared rule reference")
    rejects("actor pip " + propose.replace("by pip", "by bob"), "undeclared actor")
    assert typecheck(propose + "actor pip")
    print("PASS program-wide actor declaration")
    rejects(recipe + patch + 'log "ok" } ' + forge, "not statically known")
    world = run(patch + 'log "a\n}\nb" } log "shared line" log\n"spans lines"')
    assert world.patches["p"].status == "promoted"
    assert [e["message"] for e in world.log if "message" in e] == ["a\n}\nb", "shared line", "spans lines"]
    print("PASS token-delimited statements and multiline strings")

    world = run(setup + "tick { " + forge + " " + propose + promote + " } enact c1", witnesses={"sam": {"registrar": "sam", "about": ("c1",)}, "zoe": {"registrar": "zoe", "about": ("c1",)}})
    assert world.inventory["alice", "bar"] == 1 and world.log[-1]["enacted"] == "c1"
    print("PASS tick shares runtime state")
    assert typecheck(Path(__file__).with_name("scenarios").joinpath("goron.cardl").read_text())
    print("PASS goron scenario typechecks")


if __name__ == "__main__":
    test()
