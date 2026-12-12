"""Proposal transitions and author errors through the public interpreter."""
from cardinal import ProgramError, VerifyError, run

claim = 'propose claim("ore exists") by pip as c1'
promote = "promote c1 when evidence >= 2 with witness(sam), witness(zoe)"
revive = "revive c1 when evidence >= 2 with witness(sam), witness(zoe)"
quarantine = 'quarantine c1 because "pending"'


def test():
    for action, statement, prefix in (
        ("promote", promote, [claim]),
        ("revive", revive, [claim, quarantine]),
    ):
        for witnesses in ([], {"sam": {"registrar": "sam", "about": ("c1",)}, "zoe": {"registrar": "zoe", "about": ("c1",)}}):
            world = run("\n".join([*prefix, statement]), witnesses=witnesses)
            proposal = world.proposals["c1"]
            if witnesses:
                assert proposal.status == "promoted" and proposal.evidence == ("sam", "zoe")
                assert world.facts["c1"] == 'claim("ore exists")' and not world.errors
            else:
                error = VerifyError("missing-evidence:", "c1", "sam")
                assert proposal.status == "quarantined" and not world.facts
                assert world.errors == [error] and proposal.reasons[-1] == str(error)
                assert world.log[-1]["error"] == error
            print(f"PASS {action} with witnesses={witnesses}")

    for prefix, state, statement in (
        ([claim, quarantine], "quarantined", promote),
        ([claim, promote], "promoted", promote),
        ([claim], "proposed", revive),
        ([claim, promote], "promoted", revive),
        ([claim, promote], "promoted", quarantine),
    ):
        action = statement.split()[0]
        world = run("\n".join([*prefix, statement, claim.replace("c1", "c2"),
                               promote.replace("c1", "c2")]),
                    witnesses={"sam": {"registrar": "sam", "about": ("c1", "c2")}, "zoe": {"registrar": "zoe", "about": ("c1", "c2")}})
        error = VerifyError("invalid-state:", "c1", f"{action} not allowed from {state}")
        assert world.errors == [error] and world.log[len(prefix)]["error"] == error
        reasons = ["pending"] if state == "quarantined" else []
        assert world.proposals["c1"].reasons == reasons + [str(error)]
        assert world.proposals["c1"].status == state
        assert world.facts.get("c1") == ('claim("ore exists")' if state == "promoted" else None)
        assert world.proposals["c2"].status == "promoted" and "c2" in world.facts
        print(f"PASS {action} from {state} records invalid-state and continues")

    for statements, reasons in (([quarantine], ["pending"]),
                                ([quarantine, 'quarantine c1 because "review"'], ["pending", "review"])):
        world = run("\n".join([claim, *statements]))
        assert not world.errors and not world.facts
        assert world.proposals["c1"].status == "quarantined"
        assert world.proposals["c1"].reasons == reasons
        print(f"PASS quarantine records {reasons}")

    for statement in (promote, revive, quarantine):
        rejects(statement, "line 1: proposal unavailable: c1")
    for prefix, statement in (([claim], promote), ([claim, quarantine], revive)):
        source = "\n".join([*prefix, statement.replace(">= 2", ">= 0")])
        rejects(source, f"line {len(prefix) + 1}: invalid threshold: 0", numbered_instances=["c1"])


def rejects(source, message, **setup):
    try:
        run(source, **setup)
    except ProgramError as exc:
        assert str(exc) == message, str(exc)
    else:
        raise AssertionError(f"accepted invalid program: {source}")
    print(f"PASS {source.splitlines()[-1]} raised {message}")


if __name__ == "__main__":
    test()
