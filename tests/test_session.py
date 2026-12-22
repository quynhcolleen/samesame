import unittest

from samesame.fingerprint import Fingerprint
from samesame.matcher import Pair
from samesame.session import Session


def image(name, side):
    return Fingerprint(name, side, side, side, 0.0, name.encode(), 0, 0, b"")


class SessionTest(unittest.TestCase):
    """Nhóm 0-1-2 (2 lớn nhất), nhóm 3-4, và 5 chỉ giống 4 khi nới lỏng."""

    def setUp(self):
        images = [image(n, s) for n, s in zip("abcdef", (30, 40, 50, 20, 10, 5))]
        pairs = [
            Pair(0, 1, 99, False), Pair(0, 2, 85, False), Pair(1, 2, 90, False),
            Pair(3, 4, 82, False), Pair(4, 5, 70, False),
        ]
        self.s = Session(images, pairs, 80)

    def at(self):
        return self.s.current and self.s.current.images

    def test_walk_shows_each_group_once_with_largest_first(self):
        seen = []
        while self.s.current:
            seen.append((self.at(), self.s.done + 1, self.s.total))
            self.s.finish()
        self.assertEqual(seen, [((2, 1, 0), 1, 2), ((3, 4), 2, 2)])
        self.assertEqual(self.s.current, None)
        self.assertEqual((self.s.done, self.s.total), (2, 2))

    def test_group_score_is_the_least_similar_pair(self):
        self.assertEqual(self.s.current.score, 85)
        self.assertFalse(self.s.current.exact)

    def test_deleting_some_keeps_the_rest_and_moves_on(self):
        self.s.finish([0, 1])
        self.assertEqual(self.at(), (3, 4))
        self.assertEqual([im.path for im in self.s.deleted], ["a", "b"])

    def test_partial_failure_stays_on_the_group(self):
        self.s.finish([0], complete=False)
        self.assertEqual(self.at(), (2, 1))
        self.assertEqual((self.s.done, self.s.total), (0, 2))
        self.s.reopen(self.s.last_step, [0])
        self.assertEqual(self.at(), (2, 1, 0))

    def test_nothing_deleted_and_incomplete_changes_nothing(self):
        self.s.finish([], complete=False)
        self.assertIsNone(self.s.last_step)

    def test_back_goes_through_all_steps_in_order(self):
        self.assertIsNone(self.s.last_step)
        self.s.finish([0])
        self.s.finish()
        step = self.s.last_step
        self.assertEqual(step.deleted, [])
        self.s.reopen(step)
        self.assertEqual(self.at(), (3, 4))
        step = self.s.last_step
        self.assertEqual(step.deleted, [0])
        self.s.reopen(step, [0])
        self.assertEqual(self.at(), (2, 1, 0))
        self.assertEqual(self.s.deleted, [])
        self.assertIsNone(self.s.last_step)

    def test_undo_older_deletion(self):
        self.s.finish([0])
        self.s.finish()
        self.s.reopen(self.s.last_deletion, [0])
        self.assertEqual(self.at(), (2, 1, 0))
        self.assertIsNone(self.s.last_deletion)
        self.assertEqual((self.s.done, self.s.total), (1, 2))

    def test_reopen_when_nothing_could_be_restored(self):
        self.s.finish([0])
        self.s.reopen(self.s.last_step, [])
        self.assertEqual(self.at(), (2, 1))
        self.assertEqual(len(self.s.deleted), 1)
        self.assertIsNone(self.s.last_step)

    def test_looser_threshold_only_brings_new_pairs(self):
        self.s.finish()
        self.s.finish()
        self.s.set_threshold(65)
        self.assertEqual(self.at(), (4, 5))

    def test_threshold_keeps_current_group(self):
        self.s.finish()
        self.s.set_threshold(65)
        self.assertEqual(self.at(), (3, 4, 5))
        self.s.set_threshold(95)
        self.assertIsNone(self.s.current)
        self.s.set_threshold(80)
        self.assertEqual(self.at(), (3, 4))

    def test_missing_images_leave_the_group(self):
        self.s.mark_missing([0])
        self.assertEqual(self.at(), (2, 1))
        self.s.mark_missing([1])
        self.assertEqual(self.at(), (3, 4))
        self.assertEqual(self.s.deleted, [])

    def test_empty(self):
        s = Session([], [])
        self.assertIsNone(s.current)
        s.finish()
        self.assertIsNone(s.last_step)


if __name__ == "__main__":
    unittest.main()
