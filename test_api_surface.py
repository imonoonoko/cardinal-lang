"""Stable host API names in SPEC §4.37."""
import unittest

import cardinal
import livepatch
import persistence


CARDINAL_NAMES = (
    "run", "resume", "typecheck", "definition_hashes", "required_capabilities",
    "language_version", "format_diagnostic",
    "World", "Proposal", "Patch", "ADT", "VerifyError",
    "ProgramError", "TypeError", "LimitError", "CapabilityError", "GenerationError",
    "GenerationProvider", "MockProvider",
)


class ApiSurface(unittest.TestCase):
    def test_stable_names_exist(self):
        for module, names in (
            (cardinal, CARDINAL_NAMES),
            (livepatch, ("apply_live_patch", "rollback_patch")),
            (persistence, (
                "serialize_world", "deserialize_world", "save_world", "load_world",
                "world_hash", "run_with_replay", "resume_with_replay", "replay_world",
                "serialize_replay_log", "deserialize_replay_log",
            )),
        ):
            for name in names:
                with self.subTest(module=module.__name__, name=name):
                    self.assertTrue(hasattr(module, name))

    def test_cardinal_exports(self):
        self.assertCountEqual(cardinal.__all__, CARDINAL_NAMES)

    def test_imported_names_are_excluded(self):
        for name in ("copy", "json", "hashlib", "re", "sys"):
            with self.subTest(name=name):
                self.assertNotIn(name, cardinal.__all__)


if __name__ == '__main__':
    unittest.main()
