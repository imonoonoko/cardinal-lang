"""N8 execution limits, trial isolation and lifetime accounting."""
import json
import unittest

import cardinal as c
import persistence as p
from livepatch import rollback_patch


QUEST = '''proc offer() author { narrate "news" invent quest("deliver wheat") by tom as q }
author { call offer() }
promote q when evidence >= 2 with witness(milla), log_ref(#delivery)'''
INPUTS = dict(witnesses={"milla": {"registrar": "milla", "about": ("q", "patch")}}, events={"delivery": {"registrar": "delivery", "about": ("q",)}})
PATCH = '''amend patch layer L2 by tom origin user with witness(milla) {
    propose quest("deliver wheat") by tom as q
    promote q when evidence >= 2 with witness(milla), log_ref(#delivery)
}'''


class LimitsTests(unittest.TestCase):
    def test_default_usage(self):
        world = c.run(QUEST, **INPUTS)
        self.assertEqual(world.facts, {"q": 'quest("deliver wheat")'})
        self.assertEqual(world.usage, dict(steps=6, author=2, evidence=2))

    def test_steps_diagnostic_is_deterministic(self):
        for declaration, host in [("", {"steps": 1}), ("limits { steps: 1 }", None)]:
            source = declaration + '\nlog "ok"\nlog "stop"'
            for _ in range(2):
                with self.assertRaises(c.LimitError) as caught:
                    c.run(source, limits=host)
                self.assertEqual(str(caught.exception), "limit-exceeded: steps exceeded 1")
                self.assertEqual((caught.exception.line, caught.exception.excerpt), (3, 'log "stop"'))

    def test_minimum_in_both_directions(self):
        for host, declared in [(2, 10), (10, 2)]:
            source = f'log "a" log "b" log "c" limits {{ steps: {declared} }}'
            with self.assertRaisesRegex(c.LimitError, "^limit-exceeded: steps exceeded 2$"):
                c.run(source, limits={"steps": host})

    def test_author_stops_before_provider_call(self):
        class CountingProvider(c.MockProvider):
            def __init__(self):
                self.calls = []

            def narrate(self, seed):
                self.calls.append("narrate")
                return seed

            def invent(self, seed, actor):
                self.calls.append("invent")
                return seed

        provider = CountingProvider()
        with self.assertRaisesRegex(c.LimitError, "^limit-exceeded: author exceeded 1$") as caught:
            c.run('author { narrate "one"\ninvent "two" by tom as q }',
                  provider=provider, limits={"author": 1})
        self.assertEqual(caught.exception.line, 2)
        self.assertEqual(provider.calls, ["narrate"])

    def test_evidence_charged_at_verify_entry(self):
        with self.assertRaisesRegex(c.LimitError, "^limit-exceeded: evidence exceeded 1$"):
            c.run(QUEST, limits={"evidence": 1})
        world = c.run('propose 1 by tom as q promote q when evidence >= 2 with witness(a), witness(b)')
        self.assertEqual(world.usage["evidence"], 2)
        c.resume(world, 'revive q when evidence >= 2 with witness(a), witness(b)', witnesses={w: {"about": ["q"], "registrar": w} for w in "ab"})
        self.assertEqual(world.usage["evidence"], 4)

    def test_amend_trial_and_rollback(self):
        start = dict(steps=1, author=0, evidence=1)
        for limits, reason in [({"steps": 2}, "steps exceeded 2"),
                               ({"evidence": 2}, "evidence exceeded 2")]:
            world = c.run(PATCH, limits=limits, **INPUTS)
            self.assertEqual(world.patches["patch"].status, "quarantined")
            self.assertEqual(world.patches["patch"].reasons, ["limit-exceeded: " + reason])
            self.assertEqual(world.usage, dict(start, steps=3, evidence=1 if "steps" in limits else 3))
            self.assertFalse(world.proposals)

        predicted = c.World(usage=start.copy())
        c.resume(predicted, PATCH.split("{", 1)[1].rsplit("}", 1)[0], **INPUTS)
        world = c.run(PATCH, limits={"steps": 3, "evidence": 3}, **INPUTS)
        self.assertEqual(world.patches["patch"].status, "promoted")
        self.assertEqual(world.usage, predicted.usage)
        restored = p.deserialize_world(p.serialize_world(world))
        self.assertEqual(rollback_patch(restored, "patch").usage, start)

    def test_static_limits(self):
        for item in ["steps: 0", "steps: -1", "other: 2", "author: 1 + 2", "steps: true"]:
            with self.subTest(item=item), self.assertRaisesRegex(c.TypeError, "invalid-limit:"):
                c.typecheck("limits { " + item + " }")
        for host in [{"steps": True}, {"steps": -1}, {"extra": 2}, []]:
            with self.assertRaisesRegex(c.TypeError, "invalid-limit:"):
                c.typecheck("", limits=host)
        with self.assertRaisesRegex(c.TypeError, "repeated-limits:"):
            c.typecheck("limits {} limits {}")
        for block in ["setup", "tick", "view tom grain as g in", "if true", "author", "proc p()",
                      "amend p layer L2 by tom origin ai"]:
            with self.subTest(block=block), self.assertRaisesRegex(c.TypeError, "top level"):
                c.typecheck(block + " { limits {} }")
        with self.assertRaisesRegex(c.TypeError, "module-statement:"):
            c.typecheck("import m", modules={"m": "module m limits {}"})
        self.assertEqual(c.typecheck("limits {}")[0].kind, "limits")

    def test_persistence_resume_and_replay(self):
        world, log = p.run_with_replay(QUEST, limits={"steps": 6}, **INPUTS)
        saved = p.serialize_world(world)
        restored = p.deserialize_world(saved)
        self.assertEqual(restored.usage, world.usage)
        self.assertEqual(p.world_hash(restored), p.world_hash(world))
        p.resume_with_replay(restored, log, 'log "continued"', limits={"steps": 7})
        self.assertEqual(restored.usage, dict(steps=7, author=2, evidence=2))
        self.assertEqual(p.world_hash(p.replay_world(log)), p.world_hash(restored))
        with self.assertRaises(c.LimitError):
            c.resume(restored, 'log "stop"', limits={"steps": 7})
        for invalid in [{}, dict(world.usage, author=True), dict(world.usage, evidence=-1),
                        dict(world.usage, other=0)]:
            doc = json.loads(saved)
            doc["world"]["usage"] = invalid
            with self.assertRaises(ValueError):
                p.deserialize_world(json.dumps(doc))


if __name__ == "__main__":
    unittest.main()
