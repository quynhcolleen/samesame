"""Dấu vân tay của một ảnh: đủ nhỏ để so hàng chục nghìn ảnh với nhau."""

import hashlib
import math
import os
from operator import mul
from statistics import median
from typing import NamedTuple

from PIL import Image

from . import loader

_N = 32
_K = 8
_COS = [[math.cos(math.pi * k * (2 * x + 1) / (2 * _N)) for x in range(_N)] for k in range(_K)]


class Fingerprint(NamedTuple):
    path: str
    width: int
    height: int
    bytes: int
    mtime: float
    digest: bytes  # trùng digest = trùng từng byte
    phash: int
    dhash: int
    tiny: bytes  # ảnh RGB 16x16

    @property
    def pixels(self):
        return self.width * self.height


def compute(path):
    stat = os.stat(path)
    im, (width, height) = loader.load(path, 256)
    gray = im.convert("L")
    with open(path, "rb") as f:
        digest = hashlib.file_digest(f, "blake2b").digest()[:16]
    return Fingerprint(
        path, width, height, stat.st_size, stat.st_mtime, digest,
        _phash(gray), _dhash(gray),
        im.resize((16, 16), Image.Resampling.BOX).tobytes(),
    )


def _phash(gray):
    """Dấu của các tần số thấp (DCT): bền với đổi cỡ, nén lại, chỉnh sáng nhẹ."""
    px = gray.resize((_N, _N), Image.Resampling.LANCZOS).tobytes()
    rows = [px[i : i + _N] for i in range(0, _N * _N, _N)]
    # cols[k][y]: hệ số ngang k của hàng y
    cols = [[sum(map(mul, cos, row)) for row in rows] for cos in _COS]
    coeffs = [sum(map(mul, cos, col)) for cos in _COS for col in cols]
    return _bits(c > m for m in [median(coeffs[1:])] for c in coeffs)


def _dhash(gray):
    """Chiều sáng/tối giữa các điểm cạnh nhau: nhạy với bố cục."""
    px = gray.resize((9, 8), Image.Resampling.BOX).tobytes()
    return _bits(px[y * 9 + x] > px[y * 9 + x + 1] for y in range(8) for x in range(8))


def _bits(flags):
    value = 0
    for flag in flags:
        value = value << 1 | flag
    return value
