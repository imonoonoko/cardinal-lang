"""World-file fidelity, continuation and execution-segment replay."""
import hashlib
import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path

import cardinal
import persistence as p
from livepatch import rollback_patch


def scenario(name):
    return (Path(__file__).parent / "scenarios" / f"{name}.cardl").read_text()


MIXED = '''setup { hold a ore x2 }
view a ore as n in { propose rng(7) + n by a as draw }
propose origin of draw by a as history
propose 1 == 1 by a as yes'''


class PersistenceTests(unittest.TestCase):
    def round_trip(self, world):
        text = p.serialize_world(world)
        self.assertEqual(text, p.serialize_world(world))
        restored = p.deserialize_world(text)
        self.assertEqual(world, restored)
        self.assertEqual(p.world_hash(world), hashlib.sha256(text.encode()).hexdigest())
        self.assertEqual(p.world_hash(world), p.world_hash(restored))
        return restored

    def test_scenarios(self):
        for name, source, inputs in [
            ("empty", "", {}), ("goron", scenario("goron"), {}),
            ("quest", scenario("quest"), {}), ("mixed", MIXED, {}),
            ("patch_ok", scenario("patch_ok"), {}),
            ("author_quest", scenario("author_quest"),
             dict(witnesses={"milla": {"registrar": "milla", "about": ("q1",)}}, events={"event42": {"registrar": "event42", "about": ("q1",)}})),
        ]:
            with self.subTest(name=name):
                result = self.round_trip(cardinal.run(source, provider=cardinal.MockProvider(), **inputs))
                if name == "quest":
                    self.assertEqual(result.proposals["q1"].status, "quarantined")
                    self.assertIsInstance(result.log[-1]["error"], cardinal.VerifyError)
                if name == "goron":
                    self.assertIn(("goron", "mithril-ore"), result.inventory)
                    self.assertEqual(result.inventory["goron", "mithril-ore"], 0)

    def test_nested_types_and_order(self):
        world = cardinal.run(MIXED)
        nested = {"$type": "literal", "entries": (cardinal.VerifyError("e", "p", "詳細"),
                                                   Counter({("a", "b"): 0}))}
        world.patch_log.append(nested)
        world.resource_provenance["a", "ore"]["extra"] = nested
        world.proposals["draw"].value = None
        result = self.round_trip(world)
        self.assertIn(("a", "b"), result.patch_log[-1]["entries"][1])
        self.assertIsInstance(result.patch_log[-1]["entries"][1], Counter)
        self.assertIs(result.proposals["yes"].value, True)
        result.proposals = dict(reversed(result.proposals.items()))
        self.assertEqual(p.world_hash(world), p.world_hash(result))

    def test_listof_list_column(self):
        source = ('type task = Deliver(place:str, items:list[int]) | Done '
                  'rule loads "" { loads(items) :- Deliver(_, items) } '
                  'propose Deliver(items:[2],place:"mill") by gm as q '
                  'promote q when evidence >= 2 with witness(ann), witness(bob) '
                  'propose listof loads by gm as rows')
        registry = {w: {"registrar": w, "about": ["q"]} for w in ("ann", "bob")}
        world = cardinal.run(source, witnesses=registry)
        self.assertEqual(self.round_trip(world).proposals["rows"].value, [[2]])
        doc = json.loads(p.serialize_world(world))
        rows = doc["world"]["proposals"]["rows"]["value"]
        self.assertEqual(rows["elem"], "list[int]")
        self.assertEqual(rows["value"], [{"type": "list", "elem": "int",
                                          "value": [{"type": "int", "value": 2}]}])
        rows["elem"] = "list[bool]"
        with self.assertRaises(ValueError):
            p.deserialize_world(json.dumps(doc))

    def test_list_rows_must_unify(self):
        world = cardinal.run("propose 1 by gm as rows")
        for value in ([[], [2]], [[], []]):
            world.proposals["rows"].value = value
            self.round_trip(world)
        for value in ([[1], [True]], [[1], 2]):
            world.proposals["rows"].value = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                p.serialize_world(world)

    def test_rollback(self):
        world = cardinal.run(scenario("patch_ok").split("amend")[0] + MIXED)
        cardinal.resume(world, scenario("patch_ok"))
        restored = self.round_trip(world)
        self.assertEqual(p.world_hash(rollback_patch(world, "p1")),
                         p.world_hash(rollback_patch(restored, "p1")))

    def test_rng_continuation(self):
        world = cardinal.run("let a = rng(7) let b = rng(3) let c = rng(7)")
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as directory:
            path = Path(directory) / "draws.json"
            p.save_world(world, path)
            restored = p.load_world(path)
        for candidate in (world, restored):
            cardinal.resume(candidate, "let d = rng(3) let e = rng(7) let f = rng(5)")
            self.assertEqual([entry["draw"] for entry in candidate.rng_log], [1, 1, 2, 2, 3, 1])
        self.assertEqual(world.rng_log, restored.rng_log)
        self.assertEqual(p.world_hash(world), p.world_hash(restored))

    def test_rng_trial_and_persisted_rollback(self):
        start = "let a = rng(7)"
        world = cardinal.run(start)
        cardinal.resume(world, "amend p layer L2 by gm origin user { let b = rng(7) let c = rng(3) }")
        self.assertEqual(world.patches["p"].status, "promoted")
        restored = rollback_patch(self.round_trip(world), "p")
        continuation = "let d = rng(7) let e = rng(3)"
        control = cardinal.run(start)
        for candidate in (control, restored, world):
            cardinal.resume(candidate, continuation)
        self.assertEqual(restored.rng_log, control.rng_log)
        self.assertEqual([entry["draw"] for entry in world.rng_log], [1, 2, 1, 3, 2])

    def test_replay(self):
        world, log = p.run_with_replay(scenario("author_quest"), numbered_instances={"r"}, witnesses={"z": {"registrar": "z", "about": ("q1",)}, "milla": {"registrar": "milla", "about": ("q1",)}},
                                       events={"event42": {"registrar": "event42", "about": ("q1",)}}, provider=cardinal.MockProvider())
        self.assertEqual(log["segments"][0]["witnesses"], {"milla": {"registrar": "milla", "about": ["q1"]}, "z": {"registrar": "z", "about": ["q1"]}})
        self.assertIn("q1", world.facts)
        p.resume_with_replay(world, log, 'propose rng(1) by tom as r')
        p.resume_with_replay(world, log, 'promote r when evidence >= 1 with backing(alias)',
                             backing={"alias": {"source": "ore", "registrar": "smith", "about": ("r",)}}, numbered_instances={"r"})
        self.assertEqual(world.proposals["r"].status, "quarantined")
        text = p.serialize_replay_log(log)
        for record in (log, log, p.deserialize_replay_log(text)):
            self.assertEqual(p.world_hash(p.replay_world(record)), p.world_hash(world))

    def test_segment_grants(self):
        world, log = p.run_with_replay('log "start"', grants=set())
        p.resume_with_replay(world, log, 'requires events log "next"',
                             grants=iter(("witnesses", "events", "events")))
        p.resume_with_replay(world, log, 'log "restricted"', grants=[])
        p.resume_with_replay(world, log, 'requires events log "default"', grants=None)
        text = p.serialize_replay_log(log)
        restored = p.deserialize_replay_log(text)
        self.assertEqual(p.serialize_replay_log(restored), text)
        segments = restored["segments"]
        self.assertEqual([s["grants"] for s in segments[:3]], [[], ["events", "witnesses"], []])
        self.assertNotIn("grants", segments[3])
        self.assertEqual(world, p.replay_world(restored))
        segments[1]["grants"] = []
        with self.assertRaises(cardinal.CapabilityError):
            p.replay_world(restored)

    def test_failed_continuation(self):
        world, log = p.run_with_replay("")
        before = p.world_hash(world)
        with self.assertRaises(cardinal.ProgramError):
            p.resume_with_replay(world, log, """propose rng(7) by a as draw
promote draw when evidence >= 0 with witness(a)""")
        self.assertEqual(p.world_hash(world), before)
        self.assertEqual(len(log["segments"]), 1)

    def test_file(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as directory:
            path = Path(directory) / "world.json"
            world = cardinal.run('propose "世界" by a as msg')
            p.save_world(world, path)
            self.assertEqual(path.read_bytes(), p.serialize_world(world).encode())
            self.assertEqual(p.world_hash(world), p.world_hash(p.load_world(path)))

    def test_invalid_documents(self):
        world, log = p.run_with_replay(MIXED)
        for text, read in [(p.serialize_world(world), p.deserialize_world),
                           (p.serialize_replay_log(log), p.deserialize_replay_log)]:
            doc = json.loads(text)
            for invalid in [text[:-1], "bad", "[]", "{}", json.dumps(dict(doc, format="wrong")),
                            json.dumps(dict(doc, version=99)), json.dumps(dict(doc, version=True)),
                            json.dumps(dict(doc, extra=None))]:
                with self.subTest(invalid=invalid[:40]), self.assertRaises(ValueError):
                    read(invalid)

    def test_invalid_fields(self):
        doc = json.loads(p.serialize_world(cardinal.run(MIXED)))
        doc["world"]["proposals"]["yes"]["value"] = {"type": "int", "value": True}
        with self.assertRaises(ValueError):
            p.deserialize_world(json.dumps(doc))
        del doc["world"]["inventory"]
        with self.assertRaises(ValueError):
            p.deserialize_world(json.dumps(doc))
        _, log = p.run_with_replay("")
        for field, bad in [("backing", None), ("events", "event"), ("witnesses", [1]),
                           ("grants", None), ("grants", "events"), ("grants", [1]),
                           ("grants", ["typo"])]:
            segment = dict(log["segments"][0], **{field: bad})
            with self.subTest(field=field), self.assertRaises(ValueError):
                p.deserialize_replay_log(json.dumps(dict(log, segments=[segment])))


if __name__ == "__main__":
    unittest.main()
