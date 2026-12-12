"""Definition identity is computed from checked source, including on replay."""
import hashlib
import json
import unittest
from unittest.mock import patch

import cardinal as c
import persistence as p
from livepatch import apply_live_patch


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


BASE = 'worth ore = 1 worth bar = 1 proc f() { log "old" } recipe bar consumes ore x3 produces bar'
EDIT = 'proc f() { log "new" } recipe bar consumes ore x2 produces bar rule fresh "ok"'
AMEND = 'amend edit layer L1 by gm origin user with witness(ann), witness(bob) { ' + EDIT + ' }'
INPUTS = dict(witnesses={w: {"registrar": w, "about": ("edit",), "expression": "{ " + EDIT.replace("produces bar", "produces bar x1") + " }"} for w in ("ann", "bob")})


class ContentAddressing(unittest.TestCase):
    def test_layout_and_normalization(self):
        a = 'proc f(n:int){let i=0001 log "\\u96ea"} rule r "\\u96ea" recipe bar consumes ore x3, ash produces slag, bar'
        b = ('// definitions\nproc f( n : int ) {\n let i = 1 // skip\n log "雪"\n}\n'
             'rule\nr "雪"\nrecipe bar consumes ash x1,\n ore x3 produces bar x1, slag')
        expected = {("proc", "f"): digest('proc f(n: int) { let i = 1 log "雪" }'),
                    ("rule", "r"): digest('rule r "雪"'),
                    ("recipe", "bar"): digest('recipe bar consumes ash x1, ore x3 produces bar x1, slag x1')}
        for source in (a, b):
            self.assertEqual(c.definition_hashes("worth ore = 1 worth ash = 1 worth slag = 1 worth bar = 1 " + source), expected)

    def test_canonical_statements(self):
        canonical = (
            'proc f(x: list[int], y: bool) { propose (1 + 2) by a as q '
            'promote q when evidence >= 2 with witness(b), log_ref(#e) '
            'retract q when evidence with material(m) revive q when evidence with backing(b) '
            'quarantine q because "reason" forge r by a transfer ore x1 from a to b '
            'discard ore x2 by b draw ore x1 from source by a enact q call g(1, true) '
            'if y { emit e } else { if false { } else { } } '
            'view a ore as v in { tick { repeat 3 { log "yes" } } } }')
        source = canonical.replace('else { if false { } else { } }', 'else if false {} else {}')
        self.assertEqual(c.definition_hashes(source)[("proc", "f")], digest(canonical))
        author = 'proc art() author { invent "雪" by a as q narrate "雪" }'
        self.assertEqual(c.definition_hashes(author)[("proc", "art")], digest(author))

    def test_sensitivity(self):
        for source, old, new in [
                (BASE, '"old"', '"new"'), ('proc f(x:int) {}', 'int', 'str'),
                ('rule r "law"', 'law', 'other'), (BASE, 'ore', 'dust'), (BASE, 'x3', 'x2'),
                ('proc f() {}', 'f()', 'g()')]:
            with self.subTest(new=new):
                self.assertNotEqual(set(c.definition_hashes(source).values()),
                                    set(c.definition_hashes(source.replace(old, new)).values()))

    def test_registry(self):
        modules = {"m": 'module m proc private() {} export rule r "ok"'}
        source = ('import m(r) world home actor a worth ore = 1 source ore budget 3 '
                  'gate threshold 2 opposes 1, 2 recipe loop consumes ore produces ore')
        self.assertEqual(set(c.definition_hashes(source, modules)),
                         {("proc", "private"), ("rule", "r"), ("recipe", "loop")})
        for invalid in ('call missing()', 'proc f() {} proc f() {}', 'rule r "" rule r ""',
                        'recipe r consumes a produces b recipe r consumes a produces b'):
            with self.assertRaises(c.TypeError):
                c.definition_hashes(invalid)
        with patch.object(c.hashlib, "sha256") as sha:
            sha.return_value.hexdigest.return_value = "0" * 64
            with self.assertRaisesRegex(c.ProgramError, "definition-hash-collision:"):
                c.definition_hashes(BASE)

    def test_execution_paths(self):
        expected = c.definition_hashes(BASE)
        self.assertEqual(expected, c.definition_hashes(BASE))
        observed = []
        classify = c._classify_definitions

        def capture(*args):
            result = classify(*args)
            observed.append(result[0])
            return result

        with patch.object(c, "_classify_definitions", side_effect=capture):
            world, log = p.run_with_replay(BASE, limits={"steps": 1})
            self.assertEqual(world.usage["steps"], 1)
            fragment = 'proc f() { log "again" }'
            p.resume_with_replay(world, log, fragment)
            self.assertEqual(p.replay_world(log), world)
        resumed = c.definition_hashes(fragment)
        self.assertEqual(observed, [expected, resumed, expected, resumed])

    def test_live_patch(self):
        before, after = c.definition_hashes(BASE), c.definition_hashes("worth ore = 1 worth bar = 1 " + EDIT)
        result = apply_live_patch(BASE, AMEND, **INPUTS)
        self.assertEqual(result.status, "promoted", result.reasons)
        changes = tuple(dict(kind=k, name=n, before=before.get((k, n)), after=h)
                        for (k, n), h in after.items())
        self.assertEqual(result.world.patches["edit"].definition_changes, changes)
        self.assertEqual(result.world.patch_log[-1]["definition_changes"], changes)
        for denied in (apply_live_patch(BASE, AMEND),
                       apply_live_patch(BASE, AMEND, regression=lambda *_: False, **INPUTS)):
            self.assertEqual(denied.status, "quarantined")
            self.assertNotIn("definition_changes", denied.world.patch_log[-1])
            if "edit" in denied.world.patches:
                self.assertEqual(denied.world.patches["edit"].definition_changes, ())

    def test_persistence(self):
        world = c.run(BASE + ' ' + AMEND, **INPUTS)
        saved = p.serialize_world(world)
        self.assertEqual(p.deserialize_world(saved), world)
        doc = json.loads(saved)
        self.assertEqual(doc["version"], 2)
        del doc["world"]["patches"]["edit"]["definition_changes"]
        del doc["world"]["patch_log"][-1]["definition_changes"]
        legacy = p.deserialize_world(json.dumps(doc))
        self.assertEqual(legacy.patches["edit"].definition_changes, ())


if __name__ == "__main__":
    unittest.main()
