"""N1 expressions through the Cardinal interpreter."""
from pathlib import Path

from cardinal import ProgramError, TypeError, run


def propose(expr):
    return f"propose {expr} by pip as p"


def values(cases):
    for expression, expected in cases:
        value = run(propose(expression)).proposals["p"].value
        assert type(value) is type(expected) and value == expected, (expression, value)


def rejects(source, error, message):
    try:
        run(source)
    except ProgramError as exc:
        assert type(exc) is error and message in str(exc), (source, exc)
    else:
        raise AssertionError(source)


def arithmetic():
    values([("(1 + 2 * 3)", 7), ("((1 + 2) * 3)", 9), ("(0 - 5)", -5),
            ("10 % 3", 1), ("7 / 2", 3), ("(0 - 7) / 2", -3), ("-7 % 2", -1),
            ("99999999999999999999 / -2", -49999999999999999999)])


def strings():
    values([('("ab" + "cd")', "abcd"), ('"鉱石"', "鉱石"), (r'"a\nb"', "a\nb")])
    world = run('''rule r1 "first"
        propose claim("ore exists") by pip as c
        promote c when evidence >= 2 with witness(milla), witness(zoe)
        propose r1 by pip as r
        promote r when evidence >= 2 with witness(milla), witness(zoe)''', witnesses={"milla": {"registrar": "milla", "about": ("c", "r")}, "zoe": {"registrar": "zoe", "about": ("c", "r")}})
    assert world.facts == {"c": 'claim("ore exists")', "r": "r1"}


def inventory_logic():
    world = run('''worth mithril-ore = 1 worth bar = 1 recipe make-bar consumes mithril-ore produces bar setup { hold goron mithril-ore x1 }
        propose (count(goron, mithril-ore) >= 1) by pip as before
        forge make-bar by goron
        propose (count(goron, mithril-ore) == 0) by pip as after''')
    assert all(world.proposals[p].value is True for p in ("before", "after"))
    values([("false or not 2 <= 1 and 4 != 3", True), ("not not false", False)])


def thresholds():
    intro = propose("1") + "\n"
    gate = "promote p when evidence >= "
    proof = " with witness(milla)"
    world = run(intro + gate + "1 + 1" + proof, witnesses={"milla": {"registrar": "milla", "about": ("p",)}})
    assert world.errors[0].detail == "count=1 < threshold=2"
    for expr in ("1 - 1", "-1"):
        world = run(intro + gate + expr + proof, witnesses={"milla": {"registrar": "milla", "about": ("p",)}})
        assert world.errors[0].detail == "count=1 < threshold=2"
    rejects(intro + gate + '"1"' + proof, TypeError, "threshold must be int")
    rejects(intro + gate + "000" + proof, TypeError, "invalid threshold: 000")
    world = run('setup { hold pip ore x1 }\n' + intro + 'quarantine p because "pending"\n'
                + "revive p when evidence >= count(pip, ore)" + proof + ", witness(zoe)", witnesses={"milla": {"registrar": "milla", "about": ("p",)}, "zoe": {"registrar": "zoe", "about": ("p",)}})
    assert world.facts == {"p": "1"}


def type_errors():
    for expr in ('1 + "a"', '"a" - "b"', 'not 1', '1 and true', '1 < "a"',
                 '-"a"', '1 == "a"', 'true + false'):
        rejects(propose(expr), TypeError, "type-mismatch")
    for expr in ("5 / 0", "false and 5 % 0 == 1"):
        rejects(propose(expr), TypeError, "division by zero")
    rejects('rule r "text"\n' + propose('r + "!"'), TypeError, "rule reference is only allowed")
    rejects('author { invent not 1 by pip as p }', TypeError, "type-mismatch")
    run('rule r "text" author { invent r by pip as p }')
    rejects(propose("1 < 2 < 3"), ProgramError, "expected by")


def runtime_errors():
    for op in ("/", "%"):
        rejects(propose(f"10\n{op} count(nobody, nothing)"), ProgramError, "line 2: division by zero")


def short_circuit():
    values([("(false and (10 / count(nobody, nothing) > 1))", False),
            ("(true or (10 / count(nobody, nothing) > 1))", True)])
    assert not list(run(propose("count(nobody, nothing)")).inventory)


def scenario():
    source = (Path(__file__).parent / "scenarios/expressions.cardl").read_text()
    world = run(source, witnesses={"milla": {"registrar": "milla", "about": ("n1",)}}, events={"event42": {"registrar": "event42", "about": ("n1",)}})
    assert world.proposals["c1"].status == "promoted"
    assert world.proposals["n1"].value == 21
    assert world.facts["n1"] == "((count(goron, mithril-ore) * 10) + 1)"
    assert not world.errors


def determinism():
    source = (Path(__file__).parent / "scenarios/expressions.cardl").read_text()
    first, second = run(source), run(source)
    assert first.errors and first.errors == second.errors
    assert first.facts == second.facts and first.inventory == second.inventory
    assert first.proposals == second.proposals


if __name__ == "__main__":
    for test in (arithmetic, strings, inventory_logic, thresholds, type_errors,
                 runtime_errors, short_circuit, determinism, scenario):
        test()
        print("PASS", test.__name__)
