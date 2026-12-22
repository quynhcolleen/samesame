"""Mở ảnh từ đĩa. Không import GTK ở đầu file vì tiến trình quét cũng dùng module này."""

import warnings

from PIL import Image, ImageOps

# Ảnh panorama lớn là bình thường ở đây; Pillow chỉ từ chối khi vượt gấp đôi mức này.
Image.MAX_IMAGE_PIXELS = 400_000_000
warnings.simplefilter("ignore", Image.DecompressionBombWarning)

EXTENSIONS = frozenset(
    ".jpg .jpeg .jpe .jfif .png .webp .gif .bmp .tif .tiff .heic .heif .avif .jxl".split()
)

_ORIENTATION = 0x0112


class LoadError(Exception):
    pass


def load(path, max_side):
    """Trả về (ảnh RGB đã xoay đúng chiều và vừa trong max_side, (rộng, cao) gốc)."""
    try:
        return _load_pillow(path, max_side)
    except Exception as pillow_error:
        try:
            return _load_pixbuf(path, max_side)
        except Exception:
            raise LoadError(str(pillow_error)) from pillow_error


def _load_pillow(path, max_side):
    with Image.open(path) as im:
        size = im.size
        if im.getexif().get(_ORIENTATION, 1) in (5, 6, 7, 8):
            size = size[::-1]
        im.draft("RGB", (max_side, max_side))  # JPEG: giải mã thẳng ở cỡ nhỏ, nhanh hơn nhiều
        im = ImageOps.exif_transpose(im)
        im = _to_rgb(im)
        im.thumbnail((max_side, max_side), Image.Resampling.LANCZOS, reducing_gap=2.0)
        return im, size


def _load_pixbuf(path, max_side):
    import gi

    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf

    pixbuf = GdkPixbuf.Pixbuf.new_from_file(str(path)).apply_embedded_orientation()
    size = (pixbuf.get_width(), pixbuf.get_height())
    mode = "RGBA" if pixbuf.get_has_alpha() else "RGB"
    im = Image.frombuffer(
        mode, size, pixbuf.read_pixel_bytes().get_data(), "raw", mode, pixbuf.get_rowstride(), 1
    )
    im = _to_rgb(im)
    im.thumbnail((max_side, max_side), Image.Resampling.LANCZOS, reducing_gap=2.0)
    return im, size


def _to_rgb(im):
    """Đổi sang RGB, phần trong suốt đặt lên nền trắng."""
    if im.mode.startswith("I;16"):
        im = im.point(lambda v: v / 256).convert("L")
    if im.mode in ("RGBA", "LA", "PA", "La", "RGBa") or "transparency" in im.info:
        im = im.convert("RGBA")
        background = Image.new("RGB", im.size, "white")
        background.paste(im, mask=im.getchannel("A"))
        return background
    return im.convert("RGB")
