"""Run a shift at the orbital trading post with python3 host-examples/mod/demo_space.py."""

from cardinal_core import CardinalCore, make_element, rule_statement


def work_order(name, material):
    return {
        "type": "claim", "speaker": "kaito", "materials": [material],
        "element": {"kind": "item", "name": name, "power": 8, "cost": 5,
                    "refs": ["dock-pass"]},
    }


def main():
    # Adapt the station engineer and galley cook to the core's crafting roles.
    station = CardinalCore(npcs={
        "kaito": {"profession": "blacksmith", "inventory": {"titanium": 2, "circuit": 1}},
        "mira": {"profession": "baker", "inventory": {"nutrient": 2}},
    })
    station.register_seed(make_element("item", "dock-pass", 1, origin="seed"))
    station.register_seed(make_element("item", "ration-bar", 2, origin="seed",
                                       refs=["dock-pass"], extra={"category": "food"}))
    stock = station.npcs["kaito"]["inventory"]
    results = []

    def check(label, actual, expected):
        passed = actual == expected
        results.append(passed)
        print(f"{'PASS' if passed else 'FAIL'} {label}: {actual!r}")
        if not passed:
            print(f"  expected {expected!r}")

    wrench = work_order("plasma-wrench", "titanium")
    titanium_before = stock["titanium"]
    result, = station.apply_proposals([wrench])
    check("Engineer crafts plasma-wrench (status, titanium spent)",
          (result["status"], titanium_before - stock["titanium"]), ("accepted", 1))

    drive = work_order("warp-drive", "antimatter")
    result, = station.apply_proposals([drive])
    check("Warp-drive order awaits cargo", (result["status"], result["reasons"]),
          ("quarantined", ["maker-lacks-material: kaito has no antimatter"]))

    titanium_before = stock["titanium"]
    result, = station.apply_proposals([wrench])
    check("Resubmitted wrench order (status, titanium spent)",
          (result["status"], titanium_before - stock["titanium"]), ("duplicate", 0))

    # P3 evidence is every registered element that references the subject.
    evidence = ["ration-bar", "plasma-wrench"]
    rule = {
        "type": "rule", "pattern_id": "P3", "subject": "dock-pass",
        "count": len(evidence), "evidence": evidence,
        "proposed_rule": {"scope": "dock-pass",
                          "statement": rule_statement("dock-pass", len(evidence), "P3")},
    }
    result, = station.apply_proposals([rule])
    check("Trading post promotes dock-pass rule",
          (result["status"], [r["subject"] for r in station.rules]),
          ("accepted", ["dock-pass"]))

    stock["antimatter"] = 1
    revived = station.revive_quarantined(only_name="warp-drive")
    check("Cargo delivery releases warp-drive (result, stock, pending orders)",
          ([(r["name"], r["status"]) for r in revived], stock["antimatter"],
           len(station.quarantine)), ([("warp-drive", "revived")], 0, 0))

    passed = sum(results)
    print(f"{'ALL PASS' if all(results) else 'FAILED'} {passed}/{len(results)}")
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
