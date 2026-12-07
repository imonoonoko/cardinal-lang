"""Evaluate one Cardinal amendment and gate publication on the reference scenarios."""
from collections import Counter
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


def _verify_effects(base, candidate, patch, program_source=""):
    delta = Counter()
    final_status = {}
    reasons = []
    before = candidate.snapshots[patch.id]["log"]
    branches = (entry for entry in candidate.log[len(before):] if "branch" in entry)

    forges = (entry for entry in candidate.log[len(before):] if entry["statement"].split()[0] == "forge")

    def inspect(statements):
        for stmt in statements:
            args = stmt.args
            if stmt.kind in ("view", "tick"):
                inspect(args[-1])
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
            elif stmt.kind == "propose" and args[2] not in candidate.proposals:
                reasons.append(f"effect-mismatch: proposal {args[2]} missing")
            elif stmt.kind in ("promote", "revive", "quarantine", "retract"):
                final_status[args[0]] = {"promote": "promoted", "revive": "promoted",
                                         "quarantine": "quarantined", "retract": "retracted"}[stmt.kind]
            elif stmt.kind == "call":
                # The procedure may supersede an earlier transition in this patch.
                inspect(procedures[args[0]].args[-1])

    body = cardinal.Parser("\n".join(patch.body)).parse()
    declarations = list(cardinal.Parser(program_source).parse())
    for applied in base.patches.values():
        if applied.status == "promoted":
            declarations.extend(cardinal.Parser("\n".join(applied.body)).parse())
    procedures = {stmt.args[0]: stmt for stmt in (*declarations, *body) if stmt.kind == "proc"}
    inspect(body)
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
            context = dict(witnesses={"milla": {"about": ("q1",)}},
                           events={"event42": {"about": ("q1",)}})
        elif name in ("stray", "stray_pending"):
            context = dict(witnesses={"ren": {"about": ("y1",)}},
                           events={"salvage-log": {"about": ("y1",)}})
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
                elif stmt.kind not in tables or stmt.args[0] not in tables[stmt.kind]:
                    continuation.append(stmt.raw)
            source = "\n".join(continuation)
        world = cardinal.resume(trial, source, grants=grants, **context)
        if name == "goron":
            for material, change in (("mithril-blade", 1), ("mithril-ore", 0)):
                key = "goron", material
                if world.inventory[key] != candidate.inventory[key] + change:
                    return False
        elif name in ("pip", "stray_pending"):
            pid, code = ("c1", "missing-evidence:") if name == "pip" else ("y1", "below-threshold:")
            new_errors = world.errors[len(candidate.errors):]
            if (world.proposals[pid].status != "quarantined" or pid in world.facts
                    or not any(error.code == code for error in new_errors)):
                return False
        else:
            pid = "q1" if name == "quest" else "y1"
            if world.proposals[pid].status != "promoted" or pid not in world.facts:
                return False
    return True


def _quarantine(base, fragment, reasons):
    world = deepcopy(base)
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
        return _quarantine(base, fragment, [str(exc)])

    # cardinal.run has checked the body's required layer before trial execution.
    patch = candidate.patches[fragment.id]
    if patch.status != "promoted":
        return LivePatchResult("quarantined", candidate, patch.id, list(patch.reasons))
    reasons = _verify_effects(base, candidate, patch, program_source)
    if reasons:
        return _quarantine(base, fragment, reasons)
    if patch.layer != "L3":
        try:
            passed = (_reference_regression(candidate, base, context["grants"]) if regression is None
                      else regression(candidate, base))
        except Exception as exc:
            return _quarantine(base, fragment, ["regression-failure", str(exc)])
        if not passed:
            return _quarantine(base, fragment, ["regression-failure"])
    return LivePatchResult("promoted", candidate, patch.id, [])


def rollback_patch(world, patch_id):
    """Restore the state before the most recent outstanding promotion in a new world."""
    patch = world.patches.get(patch_id)
    if patch is None:
        raise cardinal.ProgramError(f"unknown patch: {patch_id}")
    if patch.status != "promoted" or patch_id not in world.snapshots:
        raise cardinal.ProgramError(f"patch {patch_id} has no active promotion snapshot")
    for entry in reversed(world.patch_log):
        if entry["status"] == "promoted" and world.patches[entry["id"]].status == "promoted":
            if entry["id"] != patch_id:
                raise cardinal.ProgramError(f"rollback order: roll back {entry['id']} before {patch_id}")
            break
    restored = deepcopy(world)
    for name, value in restored.snapshots.pop(patch_id).items():
        setattr(restored, name, value)
    restored.patches[patch_id].status = "rolled-back"
    restored.patch_log.append({"id": patch_id, "layer": patch.layer, "actor": patch.actor,
                               "origin": patch.origin, "status": "rolled-back",
                               "reasons": [f"rollback of {patch_id}"]})
    return restored
