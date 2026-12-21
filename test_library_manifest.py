import unittest
from hashlib import sha256
from unittest.mock import patch

import cardinal
from library_manifest import build_manifest, verify_manifest


class LibraryManifest(unittest.TestCase):
    def setUp(self):
        self.modules = {"law": 'module law\nexport actor tom\nrule secret "export actor fake"\n',
                        "empty": ""}
        self.manifest = build_manifest("example", self.modules, (10, 0), (10, 3))

    def test_acceptance(self):
        self.assertEqual(self.manifest["modules"]["law"],
                         {"sha256": sha256(self.modules["law"].encode()).hexdigest(),
                          "exports": ["tom"]})
        verify_manifest(self.manifest, self.modules)
        with patch.object(cardinal, "LANGUAGE_VERSION", (10, 1)):
            verify_manifest(self.manifest, self.modules)
        cardinal.typecheck("import law", modules=self.modules)

    def test_tampered_source(self):
        self.modules["law"] += "\n"
        with self.assertRaisesRegex(ValueError, "^hash-mismatch: law$"):
            verify_manifest(self.manifest, self.modules)

    def test_incompatible_version(self):
        for low, high in [([8, 0], [8, 2]), ([9, 4], [9, 4])]:
            with self.subTest(low=low):
                self.manifest["language_version"] = {"min": low, "max": high}
                with self.assertRaisesRegex(ValueError, "^incompatible-version:"):
                    verify_manifest(self.manifest, self.modules)
        with patch.object(cardinal, "LANGUAGE_VERSION", (10, 5)):
            with self.assertRaisesRegex(ValueError, "^incompatible-version:"):
                verify_manifest(self.manifest, self.modules)

    def test_export_mismatch(self):
        self.manifest["modules"]["law"]["exports"].append("secret")
        with self.assertRaisesRegex(ValueError, "^export-mismatch: law$"):
            verify_manifest(self.manifest, self.modules)

    def test_missing_module(self):
        del self.modules["empty"]
        with self.assertRaisesRegex(ValueError, "^module-mismatch:"):
            verify_manifest(self.manifest, self.modules)


if __name__ == "__main__":
    unittest.main()
