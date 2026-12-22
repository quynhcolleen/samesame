"""Dùng Thùng rác thật, chỉ với file do chính test tạo ra."""

import os
import shutil
import tempfile
import unittest

from samesame import trash


class TrashTest(unittest.TestCase):
    def setUp(self):
        # /tmp thường không có Thùng rác nên tạo ngay trong thư mục dự án.
        self.dir = tempfile.mkdtemp(prefix="test_trash_", dir=os.path.dirname(__file__))
        self.addCleanup(shutil.rmtree, self.dir)
        self.path = os.path.join(self.dir, "ảnh thử nghiệm.jpg")
        self.write("một")

    def write(self, text):
        with open(self.path, "w") as f:
            f.write(text)

    def test_round_trip(self):
        trash.trash(self.path)
        self.assertFalse(os.path.exists(self.path))
        trash.restore(self.path)
        with open(self.path) as f:
            self.assertEqual(f.read(), "một")

    def test_restore_never_overwrites(self):
        trash.trash(self.path)
        self.write("hai")
        with self.assertRaises(trash.TrashError):
            trash.restore(self.path)
        with open(self.path) as f:
            self.assertEqual(f.read(), "hai")
        os.remove(self.path)
        trash.restore(self.path)

    def test_missing_file(self):
        with self.assertRaises(trash.TrashError):
            trash.trash(self.path + ".khong-co")


if __name__ == "__main__":
    unittest.main()
