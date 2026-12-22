"""Tạo ảnh mẫu có nhiều chi tiết, không cần file ảnh thật."""

import random

from PIL import Image, ImageDraw, ImageFilter


def scene(seed, size=(800, 600)):
    rng = random.Random(seed)
    w, h = size

    def color():
        return tuple(rng.randrange(256) for _ in range(3))

    im = Image.new("RGB", size, color())
    draw = ImageDraw.Draw(im)
    for _ in range(14):
        x, y = rng.randrange(-w // 4, w), rng.randrange(-h // 4, h)
        box = (x, y, x + rng.randrange(w // 10, w // 2), y + rng.randrange(h // 10, h // 2))
        rng.choice((draw.ellipse, draw.rectangle))(box, fill=color())
    return im.filter(ImageFilter.GaussianBlur(1.5))
