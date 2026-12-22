"""So các dấu vân tay với nhau, chấm điểm giống và xếp thứ tự xem."""

from operator import sub
from typing import NamedTuple

# Ngưỡng ở mức lỏng nhất. Vượt bất kỳ ngưỡng nào thì không coi là giống.
MAX_PHASH = 18
MAX_DHASH = 20
MAX_COLOR = 36.0

LOOSEST = 60
STRICTEST = 99
DEFAULT = 80


class Pair(NamedTuple):
    a: int
    b: int
    score: float  # LOOSEST..100; 100 chỉ dành cho hai file trùng từng byte
    exact: bool


class Group(NamedTuple):
    images: tuple  # ảnh lớn nhất đứng đầu
    pairs: tuple

    @property
    def score(self):
        """Điểm của cặp kém giống nhất trong nhóm."""
        return min(p.score for p in self.pairs)

    @property
    def exact(self):
        return all(p.exact for p in self.pairs)


def compare(i, j, x, y):
    """Trả về Pair nếu ảnh i (x) và j (y) đủ giống, không thì None."""
    if x.digest == y.digest:
        return Pair(i, j, 100.0, True)
    p = (x.phash ^ y.phash).bit_count()
    d = (x.dhash ^ y.dhash).bit_count()
    if p > MAX_PHASH or d > MAX_DHASH:
        return None
    color = sum(map(abs, map(sub, x.tiny, y.tiny))) / len(x.tiny)
    if color > MAX_COLOR:
        return None
    distance = 0.4 * p / MAX_PHASH + 0.3 * d / MAX_DHASH + 0.3 * color / MAX_COLOR
    return Pair(i, j, min(99.0, 100 - (100 - LOOSEST) * distance), False)


def candidates(phashes, start, step):
    """Các cặp (i, j) có pHash gần nhau, với i = start, start + step, ... Chạy ở tiến trình con."""
    found = []
    for i in range(start, len(phashes), step):
        h = phashes[i]
        found += [
            (i, j)
            for j, other in enumerate(phashes[i + 1 :], i + 1)
            if (h ^ other).bit_count() <= MAX_PHASH
        ]
    return found


def order(images, pairs, threshold):
    """Lọc theo ngưỡng rồi gom các ảnh giống nhau thành danh sách Group, giống nhất lên trước."""
    parent = {}

    def find(i):
        parent.setdefault(i, i)
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    kept = [p for p in pairs if p.score >= threshold]
    for p in kept:
        parent[find(p.a)] = find(p.b)

    def rank(i):
        im = images[i]
        return (-im.pixels, -im.bytes, im.mtime, im.path)

    members, links = {}, {}
    for i in parent:
        members.setdefault(find(i), []).append(i)
    for p in kept:
        links.setdefault(find(p.a), []).append(p)
    groups = [Group(tuple(sorted(members[r], key=rank)), tuple(links[r])) for r in members]
    return sorted(
        groups, key=lambda g: (-max(p.score for p in g.pairs), images[g.images[0]].path)
    )
