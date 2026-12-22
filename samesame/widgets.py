"""Các khối hiển thị ảnh dùng trong cửa sổ chính."""

import os
from datetime import datetime

from gi.repository import Adw, GLib, GObject, Gtk, Pango


def count(n):
    return f"{n:,}".replace(",", ".")


def size(n):
    return GLib.format_size(n)


class Photo(Gtk.Stack):
    """Khung ảnh: đang tải, ảnh, hoặc báo lỗi."""

    def __init__(self, min_height=-1):
        super().__init__(
            vexpand=True, css_classes=["photo"], overflow=Gtk.Overflow.HIDDEN, height_request=min_height
        )
        self.picture = Gtk.Picture(content_fit=Gtk.ContentFit.CONTAIN, can_shrink=True)
        self.add_named(self.picture, "picture")
        self.add_named(Adw.Spinner(halign="center", valign="center", width_request=32), "loading")
        self.add_named(Gtk.Label(
            label="Không mở được ảnh này", wrap=True, justify=Gtk.Justification.CENTER,
            css_classes=["dim-label"],
        ), "error")

    def describe(self, image):
        self.picture.set_alternative_text(os.path.basename(image.path))

    def show_texture(self, texture):
        self.picture.set_paintable(texture)
        self.set_visible_child_name("picture" if texture else "error")

    def show_loading(self):
        self.picture.set_paintable(None)
        self.set_visible_child_name("loading")


class Pane(Gtk.Box):
    """Một ảnh trong cặp so sánh, cùng thông tin của nó."""

    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.photo = Photo()
        self.note = Gtk.Label(halign=Gtk.Align.START, valign=Gtk.Align.START, css_classes=["note"])
        framed = Gtk.Overlay(child=self.photo)
        framed.add_overlay(self.note)

        self.name = self._label("filename", Pango.EllipsizeMode.MIDDLE)
        self.facts = self._label("facts")
        self.place = self._label("dim-label")
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        for label in (self.name, self.facts, self.place):
            text.append(label)
        self.append(framed)
        self.append(text)

    @staticmethod
    def _label(css, ellipsize=Pango.EllipsizeMode.END):
        return Gtk.Label(xalign=0, ellipsize=ellipsize, css_classes=[css])

    def describe(self, image, other, root):
        self.photo.describe(image)
        self.name.set_label(os.path.basename(image.path))
        self.facts.set_label(f"{image.width} × {image.height}, {size(image.bytes)}")
        folder = os.path.relpath(os.path.dirname(image.path), root)
        date = datetime.fromtimestamp(image.mtime).strftime("%d/%m/%Y %H:%M")
        self.place.set_label(f"{'Thư mục gốc' if folder == '.' else folder}, {date}")
        for label in (self.name, self.place):
            label.set_tooltip_text(f"{image.path}\n{date}")
        note = (
            "Lớn hơn" if image.pixels > other.pixels
            else "Nặng hơn" if image.pixels == other.pixels and image.bytes > other.bytes
            else ""
        )
        self.note.set_label(note)
        self.note.set_visible(bool(note))


class Tile(Gtk.Overlay):
    """Một ảnh trong lưới. Bấm để đánh dấu xóa, bấm lần nữa để bỏ."""

    def __init__(self, image, number, largest, root, on_marked, on_zoom):
        super().__init__(hexpand=True)
        name = os.path.basename(image.path)
        self.photo = Photo(min_height=130)
        self.photo.describe(image)
        badge = Gtk.Label(
            label="Sẽ xóa", halign=Gtk.Align.START, valign=Gtk.Align.START, css_classes=["badge"]
        )
        framed = Gtk.Overlay(child=self.photo)
        framed.add_overlay(badge)

        facts = f"{image.width} × {image.height}, {size(image.bytes)}"
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        for label, css, ellipsize in (
            (name, "tile-name", Pango.EllipsizeMode.MIDDLE),
            (f"{facts} (lớn nhất)" if largest else facts, "better" if largest else "facts",
             Pango.EllipsizeMode.END),
        ):
            text.append(Gtk.Label(label=label, xalign=0, ellipsize=ellipsize, css_classes=[css]))
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.append(framed)
        box.append(text)

        folder = os.path.relpath(os.path.dirname(image.path), root)
        key = f"\nPhím {number} để đánh dấu" if number <= 9 else ""
        self.toggle = Gtk.ToggleButton(
            child=box, css_classes=["flat", "tile"],
            tooltip_text=f"{name}\n{'Thư mục gốc' if folder == '.' else folder}{key}",
        )
        self.toggle.update_property([Gtk.AccessibleProperty.LABEL], [f"Đánh dấu xóa {name}"])
        self.toggle.bind_property("active", badge, "visible", GObject.BindingFlags.SYNC_CREATE)
        self.toggle.connect("toggled", lambda *_: on_marked())
        self.set_child(self.toggle)

        zoom = Gtk.Button(
            icon_name="zoom-in-symbolic", tooltip_text="Xem lớn", halign=Gtk.Align.END,
            valign=Gtk.Align.START, margin_top=14, margin_end=14, css_classes=["osd", "circular"],
        )
        zoom.connect("clicked", lambda *_: on_zoom())
        self.add_overlay(zoom)

    @property
    def marked(self):
        return self.toggle.get_active()

    @marked.setter
    def marked(self, value):
        self.toggle.set_active(value)
