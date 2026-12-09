import unittest
import cardinal

class SymbolicIndexCheck(unittest.TestCase):
    def test_task_d_shape_accepted_with_all_ids(self):
        w = cardinal.run("repeat 300 as i { propose rng(7) by gm as q[i] }")
        self.assertEqual(len(w.proposals), 300)
        self.assertIn("q299", w.proposals)

    def test_affine_embedding_ids(self):
        w = cardinal.run("repeat 5 as i { propose 1 by a as q[2*i+1] }")
        self.assertEqual(sorted(w.proposals), ["q1", "q3", "q5", "q7", "q9"])

    def test_affine_negative_slope_ids(self):
        w = cardinal.run("repeat 5 as i { propose 1 by a as q[10-2*i] }")
        self.assertEqual(sorted(w.proposals), ["q10", "q2", "q4", "q6", "q8"])

    def test_fast_path_detects_external_collision(self):
        with self.assertRaises(cardinal.TypeError) as cm:
            cardinal.typecheck("propose 1 by a as q7\nrepeat 5 as i { propose 1 by a as q[2*i+1] }")
        self.assertIn("repeated proposal q7", str(cm.exception))

    def test_fast_path_detects_plain_collision(self):
        with self.assertRaises(cardinal.TypeError) as cm:
            cardinal.typecheck("propose 1 by a as q3\nrepeat 5 as i { propose 1 by a as q[i] }")
        self.assertIn("repeated proposal q3", str(cm.exception))

    def test_negative_going_embedding_falls_back_and_raises(self):
        with self.assertRaises(cardinal.TypeError) as cm:
            cardinal.typecheck("repeat 5 as i { propose 1 by a as q[3-i] }")
        self.assertIn("proposal-index: expected nonnegative int", str(cm.exception))

    def test_index_in_value_still_checked_per_iteration(self):
        w = cardinal.run("repeat 5 as i { propose i by a as q[i] }")
        self.assertEqual([w.proposals[f"q{i}"].value for i in range(5)], [0, 1, 2, 3, 4])

    def test_zero_count_body_still_checked(self):
        with self.assertRaises(cardinal.TypeError):
            cardinal.typecheck("repeat 0 as i { propose \"a\" + 1 by a as q[i] }")
        w = cardinal.run("repeat 0 as i { propose 1 by a as q[i] }")
        self.assertEqual(len(w.proposals), 0)

if __name__ == "__main__":
    unittest.main()
