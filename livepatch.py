"""Evaluate one Cardinal amendment and gate publication on the reference scenarios."""
from collections import Counter, deque
from copy import deepcopy
from pathlib import Path
from dataclasses import dataclass

if __package__:
    from . import cardinal
else:
    import cardinal


@dataclass
class LivePatchResult:
    status: str
    world: cardinal.World | None
    patch_id: str | None
    reasons: list[str]


def _verify_effects(base, candidate, patch, program_source="", *, procedures=None,
                    handlers=None, bindings=()):
    delta = Counter()
    final_status = {}
    reasons = []
    log = candidate.log[len(base.log):]
    branches = (entry for entry in log if "branch" in entry)
    forges = (entry for entry in log if entry["statement"].split()[0] == "forge")
    emits = (entry for entry in log if "event" in entry)
    bindings = iter(bindings)
    pending = deque()
    delivering = False
    iterations_left = candidate.usage["steps"] - base.usage["steps"]

    def resolved(stmt):
        raw, value = next(bindings, (None, None))
        return value if raw == stmt.raw else None

    def inspect(statements):
        nonlocal delivering, iterations_left
        for stmt in statements:
            args = stmt.args
            if stmt.kind == "repeat":
                expr, children = args
                count = expr[2] if expr[0] == "int" else resolved(stmt)
                if type(count) is not int or not 0 <= count <= iterations_left:
                    reasons.append("effect-mismatch: missing or invalid repeat count")
                    return
                iterations_left -= count
                for _ in range(count):
                    inspect(children)
                    if reasons:
                        return
            elif stmt.kind == "emit":
                entry = next(emits, {})
                if entry.get("statement") != stmt.raw or entry.get("event") != args[0]:
                    reasons.append("effect-mismatch: missing or invalid emit log")
                    return
                pending.append(args[0])
            elif stmt.kind in ("view", "tick"):
                inspect(args[-1])
                # Match the isolated trial queue. Only tick flushes it; handler
                # emits join the tail and handler ticks cannot re-enter delivery.
                if stmt.kind == "tick" and not delivering:
                    delivering = True
                    while pending and not reasons:
                        inspect(handlers.get(pending.popleft(), ()))
                    delivering = False
            elif stmt.kind == "if":
                entry = next(branches, {})
                if entry.get("statement") != stmt.raw or entry.get("branch") not in ("then", "else"):
                    reasons.append("effect-mismatch: missing or invalid if branch log")
                    return
                inspect(args[1] if entry["branch"] == "then" else args[2])
            elif stmt.kind in ("draw", "discard", "transfer"):
                material, count, actor = args[:3]
                delta[actor, material] += count if stmt.kind == "draw" else -count
                if stmt.kind == "transfer":
                    delta[args[3], material] += count
            elif stmt.kind == "forge":
                recipe, actor = args
                entry = next(forges, {})
                law = candidate.recipes[recipe]
                costs, products = entry.get("consumes"), entry.get("produces")
                if entry.get("statement") != stmt.raw or costs != law["consumes"] or products != law["produces"]:
                    reasons.append(f"effect-mismatch: invalid forge log for {recipe}")
                    return
                for material, count in costs.items():
                    delta[actor, material] -= count
                for material, count in products.items():
                    delta[actor, material] += count
            elif stmt.kind == "propose":
                pid = resolved(stmt) if stmt.proposal_index else args[2]
                if pid not in candidate.proposals:
                    reasons.append(f"effect-mismatch: proposal {pid} missing")
            elif stmt.kind in ("promote", "revive", "quarantine", "retract"):
                final_status[args[0]] = {"promote": "promoted", "revive": "promoted",
                                         "quarantine": "quarantined", "retract": "retracted"}[stmt.kind]
            elif stmt.kind == "call":
                # The procedure may supersede an earlier transition in this patch.
                inspect(procedures[args[0]].args[-1])

    body = cardinal.Parser("\n".join(patch.body)).parse()
    if procedures is None or handlers is None:
        declarations = list(cardinal.Parser(program_source).parse())
        if handlers is None:
            handlers = {stmt.args[0]: stmt.args[1] for stmt in declarations if stmt.kind == "on"}
    if procedures is None:
        for applied in base.patches.values():
            if applied.status == "promoted":
                declarations.extend(cardinal.Parser("\n".join(applied.body)).parse())
        procedures = {stmt.args[0]: stmt for stmt in (*declarations, *body) if stmt.kind == "proc"}
    inspect(body)
    if next(bindings, None) is not None or next(emits, None) is not None:
        reasons.append("effect-mismatch: unused trial binding or emit log")
    for pid, status in final_status.items():
        proposal = candidate.proposals.get(pid)
        if (proposal is None or proposal.status != status
                or (pid in candidate.facts) != (status == "promoted")):
            reasons.append(f"effect-mismatch: proposal {pid} expected {status}")
    for (actor, material), change in delta.items():
        expected = base.inventory.get((actor, material), 0) + change
        actual = candidate.inventory.get((actor, material), 0)
        if actual != expected:
            reasons.append(f"effect-mismatch: {actor} {material} expected {expected} got {actual}")
    return reasons


def _reference_regression(candidate, base, grants=None):
    scenarios = Path(__file__).parent / "scenarios"
    for name in ("pip", "goron", "quest", "stray", "stray_pending"):
        context = {}
        if name == "quest":
            context = dict(witnesses={"milla": {"registrar": "milla", "about": ("q1",)}},
                           events={"event42": {"registrar": "event42", "about": ("q1",)}})
        elif name in ("stray", "stray_pending"):
            context = dict(witnesses={"ren": {"registrar": "ren", "about": ("y1",)}},
                           events={"salvage-log": {"registrar": "salvage-log", "about": ("y1",)}})
        source = (scenarios / f"{name}.cardl").read_text()
        trial = deepcopy(candidate)
        if name == "goron":
            # Exercise the candidate's laws when it already declares this recipe or source.
            tables = {"recipe": candidate.recipes, "source": candidate.sources}
            continuation = []
            for stmt in cardinal.Parser(source).parse():
                if stmt.kind == "setup":
                    fixture = cardinal.run(stmt.raw, grants=grants)
                    trial.inventory.update(fixture.inventory)
                elif stmt.kind == "worth":
                    trial.worth.setdefault(*stmt.args)
                elif stmt.kind in tables:
                    # Complete the isolated regression fixture with absent base laws.
                    law_name, value = stmt.args
                    if stmt.kind == "source":
                        trial.sources.setdefault(law_name, {"budget": value, "drawn": 0})
                    else:
                        trial.recipes.setdefault(law_name, value)
                else:
                    continuation.append(stmt.raw)
            source = "\n".join(continuation)
        pid = {"pip": "c1", "quest": "q1", "stray": "y1", "stray_pending": "y1"}.get(name)
        if pid:
            fixture_id = pid
            while fixture_id in base.proposals:
                fixture_id += "_ref"
            source = source.replace(pid, fixture_id)
            pid = fixture_id
            for registry in context.values():
                for binding in registry.values():
                    binding["about"] = (pid,)
            # Run the reference proofs against the candidate's actual law.
            source = source.replace("evidence >= 2", f"evidence >= {max(2, candidate.gate or 2)}")
        world = cardinal.resume(trial, source, grants=grants, **context)
        if name == "goron":
            for material, change in (("mithril-blade", 1), ("mithril-ore", 0)):
                key = "goron", material
                if world.inventory[key] != candidate.inventory[key] + change:
                    return False
        elif name in ("pip", "stray_pending") or (candidate.gate or 2) > 2:
            code = "missing-evidence:" if name == "pip" else "below-threshold:"
            new_errors = world.errors[len(candidate.errors):]
            if (world.proposals[pid].status != "quarantined" or pid in world.facts
                    or not any(error.code == code for error in new_errors)):
                return False
        else:
            if world.proposals[pid].status != "promoted" or pid not in world.facts:
                return False
    return True


def _quarantine(base, fragment, reasons, usage=None):
    world = deepcopy(base)
    if usage is not None:
        world.usage.update(usage)
    fragment.status = "quarantined"
    fragment.reasons = list(reasons)
    world.patches.setdefault(fragment.id, fragment)
    world.errors.extend(cardinal.VerifyError("amend-failed:", fragment.id, r) for r in reasons)
    world.patch_log.append({"id": fragment.id, "layer": fragment.layer, "actor": fragment.actor,
                            "origin": fragment.origin, "status": "quarantined", "reasons": list(reasons)})
    return LivePatchResult("quarantined", world, fragment.id, reasons)


def apply_live_patch(program_source, patch_source, regression=None, *, witnesses=(), events=(),
                     backing=None, numbered_instances=(), grants=None):
    """Evaluate a single amendment and return its gated world and decision."""
    context = dict(witnesses=witnesses, events=events, backing=backing,
                   numbered_instances=set(numbered_instances),
                   grants=None if grants is None else frozenset(grants))
    base = cardinal.run(program_source, **context)
    try:
        fragment = cardinal.parse_amend_fragment(patch_source)
    except cardinal.ProgramError as exc:
        return LivePatchResult("quarantined", base, None, [str(exc)])
    try:
        candidate = cardinal.run(program_source + "\n" + patch_source, **context)
    except cardinal.ProgramError as exc:
        return _quarantine(base, fragment, [str(exc)], getattr(exc, "attempted_usage", None))

    # cardinal.run has checked the body's required layer before trial execution.
    patch = candidate.patches[fragment.id]
    if patch.status != "promoted":
        return LivePatchResult("quarantined", candidate, patch.id, list(patch.reasons))
    if regression is not None and patch.layer != "L3":
        try:
            passed = regression(candidate, base)
        except Exception as exc:
            return _quarantine(base, fragment, ["regression-failure", str(exc)], candidate.usage)
        if not passed:
            return _quarantine(base, fragment, ["regression-failure"], candidate.usage)
    return LivePatchResult("promoted", candidate, patch.id, [])


def rollback_patch(world, patch_id):
    """Restore the state before the most recent outstanding promotion in a new world."""
    patch = world.patches.get(patch_id)
    if patch is None:
        raise cardinal.ProgramError(f"unknown patch: {patch_id}")
    if patch.status != "promoted" or patch_id not in world.snapshots:
        raise cardinal.ProgramError(f"patch {patch_id} has no active promotion snapshot")
    # A popped patch leaves its header and copy costs in usage. Bridge only
    # contiguous snapshots, so even an empty iteration breaks the chain.
    cursor = world.usage
    for entry in reversed(world.patch_log):
        if entry["status"] == "promoted" and entry.get("snapshot_usage") == cursor and world.patches[entry["id"]].status == "rolled-back":
            cursor = entry["start_usage"]
            continue
        if entry["status"] == "promoted" and world.patches[entry["id"]].status == "promoted":
            if entry["id"] != patch_id:
                raise cardinal.ProgramError(f"rollback order: roll back {entry['id']} before {patch_id}")
            if (entry.get("end_usage") != cursor or entry.get("end_errors") != len(world.errors)
                    or entry.get("end_log") != len(world.log)):
                raise cardinal.ProgramError("rollback crosses subsequent activity")
            break
    restored = deepcopy(world)
    for name, value in restored.snapshots.pop(patch_id).items():
        setattr(restored, name, value)
    restored.patches[patch_id].status = "rolled-back"
    restored.patch_log.append({"id": patch_id, "layer": patch.layer, "actor": patch.actor,
                               "origin": patch.origin, "status": "rolled-back",
                               "reasons": [f"rollback of {patch_id}"]})
    return restored
