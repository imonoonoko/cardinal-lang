import unittest

import cardinal


class TypeAnnotationTests(unittest.TestCase):
    def test_let_annotation_is_rejected(self):
        with self.assertRaisesRegex(cardinal.ProgramError, "expected ="):
            cardinal.typecheck("let x: int = 1")

    def test_signature_annotations_are_required(self):
        for source in ("func f(x):int = x", "proc f(x) {}", "func f(x:int) = x"):
            with self.subTest(source=source):
                with self.assertRaisesRegex(cardinal.ProgramError, "expected :"):
                    cardinal.typecheck(source)


if __name__ == "__main__":
    unittest.main()
