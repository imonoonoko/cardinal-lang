import unittest

from gen_docs import ROOT, render_index


class DocsFreshnessTest(unittest.TestCase):
    def test_reference_index_matches_generation(self):
        self.assertEqual((ROOT / "REFERENCE_INDEX.md").read_bytes(),
                         render_index().encode("utf-8"),
                         "Regenerate REFERENCE_INDEX.md with python3 gen_docs.py")


if __name__ == "__main__":
    unittest.main()
