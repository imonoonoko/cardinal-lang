"""Execute Cardinal language scenarios against a fresh mod core."""
import importlib.util
from pathlib import Path
from collections import Counter

if __package__:
    from . import cardinal
else:
    import cardinal

_spec = importlib.util.spec_from_file_location(
    "cardinal_core", Path(__file__).resolve().parent / "host-examples/mod/cardinal_core.py")
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)
CardinalCore = _module.CardinalCore


def run_on_core(source, witnesses=(), events=(), backing=None):
    world = cardinal.run(source, witnesses=witnesses, events=events, backing=backing)
    core = CardinalCore()

    def inventory(actor):
        return core.npcs.setdefault(actor, {"profession": "blacksmith", "inventory": {}})["inventory"]

    def claim(actor, name, materials, utterance):
        inventory(actor)
        return {"type": "claim", "speaker": actor, "materials": materials,
                "utterance": utterance, "element": {"kind": "item", "name": name}}

    for entry in world.log:
        statement = entry["statement"]
        words = statement.split()
        if words[0] == "hold":
            _, actor, material, count = words
            stock = inventory(actor)
            stock[material] = stock.get(material, 0) + int(count[1:])
        elif words[0] == "forge":
            actor = words[-1]
            products = entry["produces"]
            if sum(products.values()) != 1:
                raise cardinal.ProgramError("core forge requires one output item")
            name = next(iter(products))
            result, = core.apply_proposals([claim(actor, name, list(
                Counter(entry["consumes"]).elements()), statement)])
            if result["status"] == "accepted":
                stock = inventory(actor)
                stock[name] = stock.get(name, 0) + 1
        elif words[0] == "promote":
            pid = words[1]
            proposal = world.proposals[pid]
            kind = proposal.expression.split("(", 1)[0]
            if "error" in entry:
                # This proof marker cannot occur in a Cardinal resource ID.
                prop = claim(proposal.actor, pid, [str(entry["error"])], proposal.expression)
            else:
                prop = {"type": "element",
                    "kind": "item" if kind == "claim" else kind, "name": pid}
            core.apply_proposals([prop])
    return {"registered": list(core.registry.by_name), "quarantined": core.quarantine,
            "inventory": {actor: npc["inventory"] for actor, npc in core.npcs.items()}}
