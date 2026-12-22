import os
import shutil
import tempfile
import threading
import unittest
from unittest import mock

from PIL import Image

from samesame import loader, matcher, scanner
from tests.samples import scene


def _crash_on_bad(paths):
    if any("crash" in p for p in paths):
        os._exit(1)
    return scanner._read_batch(paths)


class ScanTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)

    def path(self, name):
        path = os.path.join(self.dir, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        return path

    def scan(self, **kwargs):
        result = scanner.scan(self.dir, **kwargs)
        names = [os.path.basename(im.path) for im in result.images]
        scores = {frozenset((names[p.a], names[p.b])): p for p in result.pairs}
        return result, scores

    def test_variants_match_and_other_scenes_do_not(self):
        base = scene(1)
        base.save(self.path("goc.png"))
        shutil.copy(self.path("goc.png"), self.path("sub/ban_sao.png"))
        base.resize((320, 240)).save(self.path("nho.jpg"))
        base.save(self.path("nen.jpg"), quality=25)
        base.save(self.path("webp.webp"), quality=60)
        exif = Image.Exif()
        exif[0x0112] = 6
        base.rotate(90, expand=True).save(self.path("xoay.jpg"), exif=exif, quality=90)
        for seed in range(2, 12):
            scene(seed).save(self.path(f"khac{seed}.jpg"))

        result, scores = self.scan()
        same = {"goc.png", "ban_sao.png", "nho.jpg", "nen.jpg", "webp.webp", "xoay.jpg"}
        self.assertEqual(result.failed, [])
        for a in same:
            for b in same - {a}:
                self.assertGreaterEqual(scores[frozenset((a, b))].score, 90, (a, b))
        for names, pair in scores.items():
            if not names <= same:
                self.assertLess(pair.score, matcher.DEFAULT, names)
        self.assertTrue(scores[frozenset(("goc.png", "ban_sao.png"))].exact)
        self.assertFalse(scores[frozenset(("goc.png", "nen.jpg"))].exact)

        rotated = next(im for im in result.images if im.path.endswith("xoay.jpg"))
        self.assertEqual((rotated.width, rotated.height), (800, 600))

    def test_flat_images_only_match_same_color(self):
        for name, color in (("trang", "white"), ("den", "black"), ("trang2", "#fefefe")):
            Image.new("RGB", (300, 300), color).save(self.path(name + ".png"))
        _, scores = self.scan()
        self.assertEqual(list(scores), [frozenset(("trang.png", "trang2.png"))])

    def test_broken_images_are_reported(self):
        scene(1).save(self.path("tot.jpg"))
        with open(self.path("hong.jpg"), "wb") as f:
            f.write(b"khong phai anh")
        open(self.path("rong.png"), "wb").close()
        result, _ = self.scan()
        self.assertEqual(len(result.images), 1)
        self.assertEqual([os.path.basename(p) for p in result.failed], ["hong.jpg", "rong.png"])

    def test_decoder_crash_only_loses_that_image(self):
        for i in range(6):
            scene(i).save(self.path(f"{i}.jpg"))
        scene(9).save(self.path("crash.jpg"))
        with mock.patch.object(scanner, "_read_batch", _crash_on_bad):
            images, failed = scanner._read_all(
                scanner.find_images(self.dir), lambda *a: None, lambda: None
            )
        self.assertEqual(len(images), 6)
        self.assertEqual([os.path.basename(p) for p in failed], ["crash.jpg"])

    def test_find_images_skips_links_hidden_and_other_files(self):
        scene(1).save(self.path("a.jpg"))
        scene(1).save(self.path("sub/b.JPG"))
        scene(1).save(self.path(".an/c.jpg"))
        open(self.path("ghi_chu.txt"), "w").close()
        os.link(self.path("a.jpg"), self.path("hard.jpg"))
        os.symlink(self.path("a.jpg"), self.path("sym.jpg"))
        os.symlink(self.dir, self.path("vong_lap"))
        self.assertEqual(len(scanner.find_images(self.dir)), 2)
        self.assertEqual(len(scanner.find_images(self.dir, recursive=False)), 1)

    def test_cancel(self):
        scene(1).save(self.path("a.jpg"))
        cancel = threading.Event()
        cancel.set()
        with self.assertRaises(scanner.Cancelled):
            self.scan(cancel=cancel)

    def test_transparent_and_16bit(self):
        Image.new("RGBA", (50, 50), (255, 0, 0, 0)).save(self.path("trong.png"))
        im, size = loader.load(self.path("trong.png"), 256)
        self.assertEqual((im.getpixel((5, 5)), size), ((255, 255, 255), (50, 50)))
        Image.new("I;16", (50, 50), 32768).save(self.path("sau16.png"))
        im, _ = loader.load(self.path("sau16.png"), 256)
        self.assertAlmostEqual(im.getpixel((5, 5))[0], 128, delta=1)


if __name__ == "__main__":
    unittest.main()
