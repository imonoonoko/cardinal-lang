"""Author-time generation and its boundary with runtime verification."""
from cardinal import GenerationError, MockProvider, TypeError, VerifyError, resume, run, typecheck


INVENT = 'author { invent quest("deliver wheat") by tom as q1 }'
PROMOTE = "promote q1 when evidence >= 2 with witness(milla), witness(zoe)"
NARRATE = 'author { narrate "a village in need" }'


def promoted_through_gate():
    world = run(INVENT + "\n" + PROMOTE, witnesses={"milla": {"registrar": "milla", "about": ("q1",)}, "zoe": {"registrar": "zoe", "about": ("q1",)}})
    proposal = world.proposals["q1"]
    assert proposal.status == "promoted"
    assert proposal.expression == world.facts["q1"] == 'quest("deliver wheat")'
    assert proposal.generated is True and proposal.provider == "mock"
    assert not world.errors


def unbacked_stays_quarantined():
    world = run(INVENT + "\npromote q1 when evidence >= 1 with backing(q1)")
    assert world.proposals["q1"].status == "quarantined"
    assert world.errors == [VerifyError("missing-evidence:", "q1", "q1")]
    assert "q1" not in world.facts


def narration_logged():
    world = run(NARRATE)
    assert world.log == [{"line": 1, "statement": 'narrate "a village in need"',
                          "narration": "a village in need", "provider": "mock", "generated": True}]
    assert not world.facts and not world.proposals


def provider_swap():
    class LiteralProvider(MockProvider):
        name = "literal"

        def invent(self, seed, actor):
            return '"wheat bread"'

    world = resume(run(""), 'author { invent "wheat" + " bread" by tom as q1 }',
                   provider=LiteralProvider())
    proposal = world.proposals["q1"]
    assert proposal.expression == '"wheat bread"'
    assert proposal.value == "wheat bread"
    assert proposal.generated is True and proposal.provider == "literal"
    assert world.log[0]["generated"] == "q1" and world.log[0]["provider"] == "literal"
    assert not world.facts


def generation_failure_quarantines():
    class FailingProvider(MockProvider):
        name = "failing"

        def invent(self, seed, actor):
            raise GenerationError("no invention")

    world = run(INVENT + """
propose claim("bread") by tom as c1
promote c1 when evidence >= 2 with witness(milla), witness(zoe)
""", provider=FailingProvider(), witnesses={"milla": {"registrar": "milla", "about": ("c1",)}, "zoe": {"registrar": "zoe", "about": ("c1",)}})
    proposal = world.proposals["q1"]
    error = VerifyError("generation-failed:", "q1", "no invention")
    assert proposal.status == "quarantined" and proposal.reasons == [str(error)]
    assert proposal.expression == proposal.value == 'quest("deliver wheat")'
    assert proposal.generated is True and proposal.provider == "failing"
    assert world.errors == [error] and world.log[0]["error"] == error
    assert world.facts == {"c1": 'claim("bread")'}


def narration_failure_recorded():
    class FailingProvider(MockProvider):
        def narrate(self, seed):
            raise GenerationError("no narration")

    world = run(NARRATE + '\nlog "continued"', provider=FailingProvider())
    error = VerifyError("generation-failed:", "narrate", "no narration")
    assert world.errors == [error] and world.log[0]["error"] == error
    assert world.log[-1]["message"] == "continued"


def runtime_never_calls_provider():
    class CountingProvider(MockProvider):
        def __init__(self):
            self.calls = []

        def narrate(self, seed):
            self.calls.append("narrate")
            return super().narrate(seed)

        def invent(self, seed, actor):
            self.calls.append("invent")
            return super().invent(seed, actor)

    provider = CountingProvider()
    world = run("""
worth wheat = 1 worth bread = 1 recipe make-bread consumes wheat produces bread setup { hold tom wheat x1 }
tick {
    forge make-bread by tom
    propose claim("bread") by tom as c1
    promote c1 when evidence >= 2 with witness(milla), witness(zoe)
}
amend p layer L2 by tom origin user { log "patch" }
""", provider=provider, witnesses={"milla": {"registrar": "milla", "about": ("c1",)}, "zoe": {"registrar": "zoe", "about": ("c1",)}})
    assert world.inventory["tom", "bread"] == 1 and "c1" in world.facts
    assert world.patches["p"].status == "promoted"
    assert provider.calls == []
    resume(world, NARRATE + "\n" + INVENT + "\n" + NARRATE, provider=provider)
    assert provider.calls == ["narrate", "invent", "narrate"]


def rejects(source, message):
    try:
        typecheck(source)
    except TypeError as exc:
        assert str(exc) == message, exc
    else:
        raise AssertionError(f"accepted {source!r}")


def author_in_runtime_context_rejected():
    message = "line 2: author-effect-in-runtime: author block is only allowed at top level"
    rejects("tick {\n" + NARRATE + "\n}", message)
    rejects("amend p layer L2 by tom origin user {\n" + INVENT + "\n}", message)


def duplicate_invent_id():
    message = "line 2: repeated proposal q1"
    rejects('propose claim("bread") by tom as q1\n' + INVENT, message)
    rejects(INVENT + "\n" + INVENT, message)


def determinism():
    source = NARRATE + "\n" + INVENT + "\n" + PROMOTE
    first = run(source, witnesses={"milla": {"registrar": "milla", "about": ("q1",)}, "zoe": {"registrar": "zoe", "about": ("q1",)}})
    second = run(source, witnesses={"milla": {"registrar": "milla", "about": ("q1",)}, "zoe": {"registrar": "zoe", "about": ("q1",)}})
    assert first.proposals == second.proposals
    assert first.facts == second.facts
    assert first.log == second.log
    assert first.errors == second.errors


if __name__ == "__main__":
    for test in (promoted_through_gate, unbacked_stays_quarantined, narration_logged,
                 provider_swap, generation_failure_quarantines, narration_failure_recorded,
                 runtime_never_calls_provider, author_in_runtime_context_rejected,
                 duplicate_invent_id, determinism):
        test()
        print(f"PASS {test.__name__}")
