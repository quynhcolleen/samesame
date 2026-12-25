"""Cửa sổ chính: chọn thư mục, quét, rồi xem từng nhóm ảnh giống nhau."""

import os
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from . import APP_NAME, loader, matcher, scanner, trash
from .session import Session
from .widgets import Pane, Photo, Tile, count, size

_VIEW_SIDE = 2048  # cỡ ảnh tối đa nạp để hiển thị
_DOUBLE_CLICK = 0.25  # giây
_CACHE = 8  # số ảnh giữ thêm trong bộ nhớ ngoài các ảnh đang cần


def _short(path):
    name = os.path.basename(path)
    return name if len(name) <= 32 else f"{name[:18]}…{name[-12:]}"


def _load_texture(path, side):
    """Chạy ở luồng nền. Trả về None nếu không mở được ảnh."""
    try:
        im, _ = loader.load(path, side)
        return Gdk.MemoryTexture.new(
            im.width, im.height, Gdk.MemoryFormat.R8G8B8, GLib.Bytes.new(im.tobytes()), im.width * 3
        )
    except Exception:
        return None


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(
            application=app, title=APP_NAME, default_width=1180, default_height=800,
            width_request=720, height_request=620,
        )
        self.root = None
        self.session = None
        self.failed = 0
        self._cancel = None
        self._busy = False  # đang xóa hoặc hoàn tác
        self._textures = OrderedDict()  # (chỉ số ảnh, cỡ) -> texture, None nếu lỗi
        self._loading = set()
        self._wanted = frozenset()  # các ảnh đang hiện hoặc sắp hiện; ảnh khác khỏi nạp
        self._tiles = []  # các ô của nhóm đang xem, rỗng nếu đang so hai ảnh
        self._shown = None  # nhóm ảnh mà lưới đang hiển thị
        self._generation = 0  # tăng mỗi lần quét, để bỏ kết quả nền đã cũ
        self._threshold_timer = 0
        self._can_delete_marked = False
        self._changed_at = 0.0  # lúc sang nhóm mới gần nhất, để bỏ qua bấm đúp
        self._work = ThreadPoolExecutor(3)  # nạp ảnh
        self._trash_work = ThreadPoolExecutor(1)  # xóa và khôi phục, không phải chờ nạp ảnh

        self.title = Adw.WindowTitle(title=APP_NAME)
        header = Adw.HeaderBar(title_widget=self.title)
        self.pages = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.pages.add_named(self._build_home(), "home")
        self.pages.add_named(self._build_scan(), "scan")
        self.pages.add_named(self._build_review(), "review")
        self.toasts = Adw.ToastOverlay(child=self.pages)
        view = Adw.ToolbarView(content=self.toasts)
        view.add_top_bar(header)
        self.set_content(view)

        drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop.connect("drop", self._on_drop)
        self.pages.add_css_class("drop-target")
        self.pages.add_controller(drop)
        # Bắt phím trước khi nút đang được chọn nhận: Space luôn là "Tiếp theo",
        # không bao giờ vô tình bấm nút Xóa.
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._on_key)
        self.add_controller(keys)
        self.connect("close-request", self._on_close)

    # --- dựng giao diện ---

    def _build_home(self):
        choose = Gtk.Button(
            label="Chọn thư mục", halign=Gtk.Align.CENTER, css_classes=["suggested-action", "pill"]
        )
        choose.connect("clicked", self._choose_folder)
        self.recursive = Adw.SwitchRow(
            title="Quét cả thư mục con", active=True, css_classes=["card"]
        )
        box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=24, halign=Gtk.Align.CENTER, width_request=320
        )
        box.append(choose)
        box.append(self.recursive)
        return Adw.StatusPage(
            title="Tìm ảnh giống nhau",
            description="Chọn một thư mục hoặc kéo thả vào đây.\nẢnh bạn xóa sẽ nằm trong Thùng rác.",
            icon_name="image-x-generic-symbolic",
            child=box,
        )

    def _build_scan(self):
        self.progress = Gtk.ProgressBar(width_request=360, halign=Gtk.Align.CENTER)
        cancel = Gtk.Button(label="Hủy", halign=Gtk.Align.CENTER, css_classes=["pill"])
        cancel.connect("clicked", lambda *_: self._cancel.set())
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24)
        box.append(self.progress)
        box.append(cancel)
        self.scan_status = Adw.StatusPage(child=box)
        return self.scan_status

    def _build_threshold(self):
        self.threshold = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, matcher.LOOSEST, matcher.STRICTEST, 1
        )
        self.threshold.set_value(matcher.DEFAULT)
        self.threshold.update_property([Gtk.AccessibleProperty.LABEL], ["Mức giống"])
        self.threshold.connect("value-changed", self._on_threshold)
        ends = Gtk.CenterBox(
            start_widget=Gtk.Label(label="Na ná"), end_widget=Gtk.Label(label="Y hệt")
        )
        help_text = Gtk.Label(
            label="Na ná bắt được nhiều ảnh hơn. Y hệt chỉ còn ảnh gần như trùng.",
            wrap=True, xalign=0, max_width_chars=32, margin_top=12, css_classes=["dim-label"],
        )
        box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, width_request=280,
            margin_top=12, margin_bottom=12, margin_start=12, margin_end=12,
        )
        # Chỉ hiện khi không tìm thấy gì, để kéo xong là bấm được ngay tại chỗ.
        self.popover_retry_button = Gtk.Button(label="Thử lại", margin_top=12, visible=False)
        self.popover_retry_button.connect("clicked", lambda *_: self.retry())
        for child in (self.threshold, ends, help_text, self.popover_retry_button):
            box.append(child)
        return Gtk.Popover(child=box)

    def _build_review(self):
        self.panes = (Pane(), Pane())
        pair = Gtk.Box(spacing=24, homogeneous=True)
        for pane in self.panes:
            pair.append(pane)

        # Lề ô trong lưới là 8, bù lại để mép ảnh thẳng hàng với phần còn lại.
        self.grid = Gtk.Grid(
            row_spacing=8, column_spacing=8, column_homogeneous=True, row_homogeneous=True
        )
        self.grid_scroll = Gtk.ScrolledWindow(
            child=self.grid, hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True,
            css_classes=["grid"],
        )
        self.photos = Gtk.Stack(vexpand=True)
        self.photos.add_named(pair, "pair")
        self.photos.add_named(self.grid_scroll, "grid")

        self.done_status = Adw.StatusPage(vexpand=True)
        again = Gtk.Button(
            label="Chọn thư mục khác", css_classes=["suggested-action", "pill"]
        )
        again.connect("clicked", self._choose_folder)
        self.done_back_button = Gtk.Button(label="Quay lại", css_classes=["pill"])
        self.done_back_button.connect("clicked", lambda *_: self.back())
        done_actions = Gtk.Box(spacing=12, homogeneous=True, halign=Gtk.Align.CENTER)
        self.retry_button = Gtk.Button(
            label="Thử lại", css_classes=["pill"],
            tooltip_text="Quét lại thư mục này với Mức giống hiện tại",
        )
        self.retry_button.connect("clicked", lambda *_: self.retry())
        done_actions.append(self.done_back_button)
        done_actions.append(self.retry_button)
        done_actions.append(again)
        self.done_status.set_child(done_actions)

        self.delete_buttons = []
        for side in (0, 1):
            button = Gtk.Button(
                label="Xóa ảnh này", css_classes=["destructive-action"],
                tooltip_text=f"Đưa ảnh bên {('trái', 'phải')[side]} vào Thùng rác (phím {side + 1})",
            )
            button.connect("clicked", lambda _b, s: self._settled() and self.delete(s), side)
            self.delete_buttons.append(button)
        # Chưa chọn gì thì nút này đánh dấu các ảnh thừa; chọn rồi thì chính nó là nút xóa,
        # nên bấm hai lần tại chỗ là xong.
        self.mark_button = Gtk.Button()
        self.mark_button.connect("clicked", self._on_mark_button)
        self.clear_button = Gtk.Button(label="Bỏ chọn", tooltip_text="Bỏ đánh dấu tất cả")
        self.clear_button.connect("clicked", lambda *_: self.clear_marks())
        self.back_button = Gtk.Button(label="Quay lại")
        self.back_button.connect("clicked", lambda *_: self.back())
        self.next_button = Gtk.Button(label="Tiếp theo", css_classes=["suggested-action"])
        self.next_button.connect("clicked", lambda *_: self.next())
        middle = Gtk.Box(spacing=12, homogeneous=True)
        middle.append(self.back_button)
        middle.append(self.next_button)
        # Hai ảnh và nhiều ảnh dùng chung hàng nút, chỉ đổi nút hai bên.
        self.sides = (Gtk.Stack(), Gtk.Stack())
        for side, button in enumerate((self.mark_button, self.clear_button)):
            self.sides[side].add_named(self.delete_buttons[side], "pair")
            self.sides[side].add_named(button, "grid")
        actions = Gtk.Box(spacing=24, homogeneous=True, css_classes=["actions"])
        for child in (self.sides[0], middle, self.sides[1]):
            actions.append(child)

        group = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20)
        group.append(self.photos)
        group.append(actions)
        self.review = Gtk.Stack()
        self.review.add_named(group, "group")
        self.review.add_named(self.done_status, "done")

        # Top bar chỉ có tiêu đề; các nút phụ nằm ở hàng này.
        self.open_button = Gtk.Button(label="Đổi thư mục")
        self.open_button.connect("clicked", self._choose_folder)
        self.undo_button = Gtk.Button(
            icon_name="edit-undo-symbolic", tooltip_text="Hoàn tác lần xóa gần nhất (Ctrl+Z)"
        )
        self.undo_button.connect("clicked", lambda *_: self.undo())
        self.threshold_button = Gtk.MenuButton(label="Mức giống", popover=self._build_threshold())
        tools = Gtk.Box(spacing=12)
        tools.append(self.undo_button)
        tools.append(self.threshold_button)
        self.hint = Gtk.Label(label="Bấm vào những ảnh muốn xóa", css_classes=["dim-label"])
        toolbar = Gtk.CenterBox(
            start_widget=self.open_button, center_widget=self.hint, end_widget=tools
        )

        # Thông báo có hàng riêng dưới cùng nên không bao giờ che nút.
        self.review_toasts = Adw.ToastOverlay(
            child=Gtk.Box(), height_request=48, css_classes=["inline-toasts"]
        )

        page = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=16,
            margin_top=12, margin_bottom=16, margin_start=24, margin_end=24,
        )
        page.append(toolbar)
        page.append(self.review)
        page.append(self.review_toasts)
        return page

    # --- chọn thư mục và quét ---

    def _choose_folder(self, *_):
        dialog = Gtk.FileDialog(title="Chọn thư mục ảnh")
        if self.root:
            dialog.set_initial_folder(Gio.File.new_for_path(self.root))
        dialog.select_folder(self, None, self._on_folder_chosen)

    def _on_folder_chosen(self, dialog, result):
        try:
            folder = dialog.select_folder_finish(result)
        except GLib.Error:
            return  # người dùng đóng hộp thoại
        self.open_folder(folder.get_path())

    def _on_drop(self, _target, files, _x, _y):
        path = files.get_files()[0].get_path() if files.get_files() else None
        if path and os.path.isdir(path):
            self.open_folder(path)
            return True
        self._toast("Hãy thả một thư mục")
        return False

    def open_folder(self, path):
        if self._busy:
            return
        if not path or not os.path.isdir(path):
            self._toast("Không mở được thư mục này")
            return
        if self._cancel:
            self._cancel.set()
        self._generation += 1
        self._cancel = threading.Event()
        self._dismiss_toasts()
        self.root = os.path.abspath(path)
        self.session = None
        folder = os.path.basename(self.root) or self.root
        self.title.set_title(APP_NAME)
        self.title.set_subtitle(folder)
        self.open_button.set_tooltip_text(f"Đang xem: {folder}")
        self.scan_status.set_title("Đang tìm ảnh")
        self.scan_status.set_description("")
        self.progress.set_fraction(0)
        self.pages.set_visible_child_name("scan")
        threading.Thread(
            target=self._scan,
            args=(self.root, self.recursive.get_active(), self._cancel, self._generation),
            daemon=True,
        ).start()

    def retry(self):
        self.threshold_button.popdown()
        self.open_folder(self.root)

    def _scan(self, root, recursive, cancel, generation):
        def progress(*args):
            GLib.idle_add(self._on_progress, generation, *args)

        try:
            result, error = scanner.scan(root, recursive, progress, cancel), None
        except scanner.Cancelled:
            result, error = None, None
        except Exception as e:
            result, error = None, e
        GLib.idle_add(self._on_scanned, generation, result, error)

    def _on_progress(self, generation, phase, done, total):
        if generation == self._generation:
            self.progress.set_fraction(done / total if total else 0)
            if phase == "read":
                self.scan_status.set_title("Đang đọc ảnh")
                self.scan_status.set_description(f"{count(done)} / {count(total)} ảnh")
            else:
                self.scan_status.set_title("Đang so sánh")
                self.scan_status.set_description("")

    def _on_scanned(self, generation, result, error):
        if generation != self._generation:
            return
        self._cancel = None
        if result is None:
            self.title.set_subtitle("")
            self.pages.set_visible_child_name("home")
            if error:
                self._toast(f"Không quét được: {error}")
            return
        self.failed = len(result.failed)
        self._textures.clear()
        self._loading.clear()
        self._shown = None
        self.session = Session(result.images, result.pairs, self.threshold.get_value())
        self.pages.set_visible_child_name("review")
        self.refresh()
        if self.failed:
            self._toast(f"Bỏ qua {count(self.failed)} ảnh không đọc được")

    # --- hiển thị nhóm hiện tại ---

    def refresh(self):
        s = self.session
        while s.current and (missing := self._missing(s.current.images)):
            s.mark_missing(missing)
        self.undo_button.set_visible(s.last_deletion is not None)
        step = s.last_step
        for button in (self.back_button, self.done_back_button):
            button.set_tooltip_text(
                "Khôi phục ảnh vừa xóa và xem lại (phím Backspace)"
                if step and step.deleted
                else "Xem lại nhóm trước (phím Backspace)"
            )
        self.done_back_button.set_visible(step is not None)
        group = s.current
        if group:
            self._show_group(group)
        else:
            self._shown, self._wanted = None, frozenset()
            self._show_done()
        self.hint.set_visible(bool(self._tiles))
        nothing_found = not s.total
        self.retry_button.set_visible(nothing_found)
        self.popover_retry_button.set_visible(nothing_found)
        self._update_buttons()

    def _missing(self, images):
        return [i for i in images if not os.path.exists(self.session.images[i].path)]

    def _show_group(self, group):
        s, images = self.session, self.session.images
        n = len(group.images)
        kind = "pair" if n == 2 else "grid"
        self.review.set_visible_child_name("group")
        for stack in (self.photos, *self.sides):
            stack.set_visible_child_name(kind)
        self.title.set_title(f"Nhóm {count(s.done + 1)} / {count(s.total)}")
        same = "Trùng hoàn toàn" if group.exact else f"Giống {'từ ' * (n > 2)}{int(group.score)}%"
        self.title.set_subtitle(f"{count(n)} ảnh, {same[0].lower()}{same[1:]}" if n > 2 else same)
        if group.images != self._shown:
            self._shown = group.images
            self._changed_at = time.monotonic()
            if kind == "pair":
                self._tiles = []
                a, b = (images[i] for i in group.images)
                self.panes[0].describe(a, b, self.root)
                self.panes[1].describe(b, a, self.root)
            else:
                self._build_tiles(group.images)
        # Nạp sẵn nhóm kế tiếp để bấm là hiện ngay.
        upcoming = s.groups[1].images if len(s.groups) > 1 else ()
        now = self._texture_keys(group.images)
        later = self._texture_keys(upcoming)[:_CACHE]
        self._wanted = frozenset(now + later)
        for key in now + later:
            self._request(key)
        self._show_textures()

    def _build_tiles(self, indexes):
        while child := self.grid.get_first_child():
            self.grid.remove(child)
        n = len(indexes)
        columns = 2 if n == 4 else 3 if n <= 6 else 4
        images = [self.session.images[i] for i in indexes]
        self._tiles = []
        for k, (index, image) in enumerate(zip(indexes, images)):
            tile = Tile(
                image, k + 1, k == 0 and image.pixels > images[1].pixels, self.root,
                self._update_buttons, lambda i=index: self._zoom(i),
            )
            self._tiles.append(tile)
            self.grid.attach(tile, k % columns, k // columns, 1, 1)
        self.grid_scroll.get_vadjustment().set_value(0)

    def _zoom(self, index):
        image = self.session.images[index]
        photo = Photo()
        photo.describe(image)
        photo.show_loading()
        view = Adw.ToolbarView(content=photo)
        view.add_top_bar(Adw.HeaderBar())
        dialog = Adw.Dialog(
            title=os.path.basename(image.path), child=view,
            content_width=max(600, self.get_width() - 80),
            content_height=max(450, self.get_height() - 60),
        )
        dialog.present(self)
        self._work.submit(
            lambda: GLib.idle_add(photo.show_texture, _load_texture(image.path, _VIEW_SIDE))
        )

    def _show_done(self):
        s = self.session
        self.review.set_visible_child_name("done")
        self._tiles = []
        self.title.set_title(APP_NAME)
        self.title.set_subtitle(os.path.basename(self.root) or self.root)
        deleted = s.deleted
        if s.total:
            self.done_status.set_icon_name("object-select-symbolic")
            self.done_status.set_title("Đã xem hết")
            text = "Bạn đã giữ lại tất cả ảnh."
            if deleted:
                total = size(sum(im.bytes for im in deleted))
                text = f"Đã đưa {count(len(deleted))} ảnh ({total}) vào Thùng rác."
        else:
            self.done_status.set_icon_name("image-x-generic-symbolic")
            if s.images:
                self.done_status.set_title("Không tìm thấy ảnh giống nhau")
                level = int(s.threshold)
                text = f"Đã so {count(len(s.images))} ảnh ở mức giống từ {level}%.\n" + (
                    "Đây đã là mức Na ná nhất." if level <= matcher.LOOSEST
                    else "Kéo Mức giống về phía Na ná rồi thử lại."
                )
            else:
                self.done_status.set_title("Không có ảnh nào")
                text = "Thư mục này không có ảnh nào đọc được."
        if self.failed:
            text += f"\nBỏ qua {count(self.failed)} ảnh không đọc được."
        self.done_status.set_description(text)

    @staticmethod
    def _texture_keys(indexes):
        n = len(indexes)
        side = _VIEW_SIDE if n == 2 else 1024 if n <= 12 else 512
        return [(i, side) for i in indexes]

    def _show_textures(self):
        views = self._tiles or self.panes
        for view, key in zip(views, self._texture_keys(self._shown)):
            if key in self._textures:
                view.photo.show_texture(self._textures[key])
            else:
                view.photo.show_loading()

    def _update_buttons(self):
        s, idle = self.session, not self._busy
        # Chỉ cho xóa khi người dùng đã thấy được mọi ảnh trong nhóm.
        seen = bool(self._shown) and all(
            key in self._textures for key in self._texture_keys(self._shown)
        )
        marked = sum(tile.marked for tile in self._tiles)
        for button in self.delete_buttons:
            button.set_sensitive(seen and idle)
        self._can_delete_marked = seen and idle and marked > 0
        self.clear_button.set_sensitive(idle and marked > 0)
        if marked:
            everything = "cả " * (marked == len(self._tiles))
            self.mark_button.set_label(f"Xóa {everything}{count(marked)} ảnh")
            self.mark_button.set_tooltip_text(
                "Đưa các ảnh đã đánh dấu vào Thùng rác, giữ ảnh còn lại (phím Delete)"
            )
            self.mark_button.add_css_class("destructive-action")
            self.mark_button.set_sensitive(self._can_delete_marked)
        else:
            self.mark_button.set_label("Chỉ giữ ảnh đầu tiên")
            self.mark_button.set_tooltip_text(
                "Đánh dấu xóa mọi ảnh trừ ảnh đầu tiên (lớn nhất), bấm lần nữa để xóa"
            )
            self.mark_button.remove_css_class("destructive-action")
            self.mark_button.set_sensitive(idle and bool(self._tiles))
        self.next_button.set_sensitive(idle and bool(self._shown) and not marked)
        self.next_button.set_tooltip_text(
            "Xóa các ảnh đã chọn hoặc bỏ chọn trước đã" if marked
            else f"Giữ {'tất cả' if self._tiles else 'cả hai'} ảnh (phím Space)"
        )
        self.undo_button.set_sensitive(idle)
        for button in (self.back_button, self.done_back_button):
            button.set_sensitive(idle and bool(s) and s.last_step is not None)

    def _request(self, key):
        if key in self._textures or key in self._loading:
            return
        self._loading.add(key)
        index, side = key
        path, generation = self.session.images[index].path, self._generation

        def load():
            # Người dùng có thể đã đi qua nhóm này trong lúc ảnh còn xếp hàng.
            skipped = generation != self._generation or key not in self._wanted
            texture = None if skipped else _load_texture(path, side)
            GLib.idle_add(self._on_texture, generation, key, texture, skipped)

        self._work.submit(load)

    def _on_texture(self, generation, key, texture, skipped):
        if generation != self._generation or not self.session:
            return
        self._loading.discard(key)
        if skipped:
            if key in self._wanted:
                self._request(key)
            return
        self._textures[key] = texture
        for old in list(self._textures):
            if len(self._textures) <= len(self._wanted) + _CACHE:
                break
            if old not in self._wanted:
                del self._textures[old]
        keys = self._texture_keys(self._shown or ())
        if key in keys:
            (self._tiles or self.panes)[keys.index(key)].photo.show_texture(texture)
            self._update_buttons()

    # --- hành động ---

    def _ready(self):
        return bool(
            self.session and self.pages.get_visible_child_name() == "review" and not self._busy
        )

    def next(self):
        if not (self._ready() and self.session.current):
            return
        if any(tile.marked for tile in self._tiles):
            self._toast("Đang có ảnh được chọn. Hãy xóa hoặc bỏ chọn trước")
            return
        self.session.finish()
        self.refresh()

    def back(self):
        step = self.session.last_step if self._ready() else None
        if not step:
            return
        if step.deleted:
            self._restore(step, going_back=True)
        else:
            self.session.reopen(step)
            self.refresh()

    def undo(self):
        step = self.session.last_deletion if self._ready() else None
        if step:
            self._restore(step)

    def _settled(self):
        """False ngay sau khi sang nhóm mới: lỡ bấm đúp thì không xóa nhầm ảnh của nhóm sau."""
        return time.monotonic() - self._changed_at > _DOUBLE_CLICK

    def _on_mark_button(self, _button):
        if any(tile.marked for tile in self._tiles):
            self.delete_marked()
        else:
            self.mark_rest()

    def mark_rest(self):
        """Đánh dấu xóa mọi ảnh trừ ảnh đầu tiên."""
        for tile in self._tiles[1:]:
            tile.marked = True

    def clear_marks(self):
        for tile in self._tiles:
            tile.marked = False

    def delete(self, side):
        """Xóa một trong hai ảnh đang so cạnh nhau."""
        if self._ready() and not self._tiles and self.delete_buttons[side].get_sensitive():
            self._delete([self._shown[side]])

    def delete_marked(self):
        if self._ready() and self._tiles and self._can_delete_marked:
            self._delete([i for i, tile in zip(self._shown, self._tiles) if tile.marked])

    def _delete(self, indexes):
        def done(deleted, error):
            self.session.finish(deleted, complete=error is None)
            if error:
                self._toast(str(error))
            elif len(deleted) == 1:
                self._offer_undo(_short(self.session.images[deleted[0]].path))
            else:
                self._offer_undo(f"{count(len(deleted))} ảnh")
            self.refresh()

        self._disk(trash.trash, indexes, done)

    def _restore(self, step, going_back=False):
        self._dismiss_toasts()

        def done(restored, error):
            # Hoàn tác hỏng hết thì giữ nguyên để còn thử lại; Quay lại thì vẫn đi tiếp.
            if restored or going_back:
                self.session.reopen(step, restored)
            if error:
                self._toast(str(error))
            elif len(restored) == 1:
                self._toast(f"Đã khôi phục {_short(self.session.images[restored[0]].path)}")
            else:
                self._toast(f"Đã khôi phục {count(len(restored))} ảnh")
            self.refresh()

        self._disk(trash.restore, step.deleted, done)

    def _disk(self, function, indexes, done):
        """Chạy thao tác Thùng rác ở luồng nền, khóa nút cho tới khi xong.

        done(các ảnh làm được, lỗi đầu tiên hoặc None)
        """
        self._busy = True
        self._update_buttons()
        paths = [(i, self.session.images[i].path) for i in indexes]

        def finish(succeeded, error):
            self._busy = False
            done(succeeded, error)

        def run():
            succeeded, first_error = [], None
            for index, path in paths:
                try:
                    function(path)
                    succeeded.append(index)
                except Exception as error:
                    first_error = first_error or error
            GLib.idle_add(finish, succeeded, first_error)

        self._trash_work.submit(run)

    def _on_threshold(self, _scale):
        # Đợi người dùng dừng kéo rồi mới lọc lại.
        if self._threshold_timer:
            GLib.source_remove(self._threshold_timer)
        self._threshold_timer = GLib.timeout_add(120, self._apply_threshold)

    def _apply_threshold(self):
        if self._busy:
            return GLib.SOURCE_CONTINUE  # đợi xóa xong để không đổi nhóm giữa chừng
        self._threshold_timer = 0
        if self.session:
            self.session.set_threshold(self.threshold.get_value())
            self.refresh()
        return GLib.SOURCE_REMOVE

    def _on_key(self, _controller, key, _code, state):
        if self.pages.get_visible_child_name() != "review" or self.get_visible_dialog():
            return False
        if self.threshold_button.get_active():
            return False  # đang chỉnh Mức giống
        modifiers = state & Gtk.accelerator_get_default_mod_mask()
        if modifiers == Gdk.ModifierType.CONTROL_MASK and key in (Gdk.KEY_z, Gdk.KEY_Z):
            self.undo()
            return True
        if modifiers:
            return False
        if self._tiles:
            digit = Gdk.keyval_to_unicode(key) - ord("1")
            if 0 <= digit < 9:
                if digit < len(self._tiles):
                    self._tiles[digit].marked = not self._tiles[digit].marked
                return True
        action = {
            Gdk.KEY_1: lambda: self.delete(0),
            Gdk.KEY_KP_1: lambda: self.delete(0),
            Gdk.KEY_2: lambda: self.delete(1),
            Gdk.KEY_KP_2: lambda: self.delete(1),
            Gdk.KEY_Delete: self.delete_marked,
            Gdk.KEY_space: self.next,
            Gdk.KEY_BackSpace: self.back,
        }.get(key)
        if action:
            action()
        return action is not None

    # --- thông báo ---

    def _toast_area(self):
        reviewing = self.pages.get_visible_child_name() == "review"
        return self.review_toasts if reviewing else self.toasts

    def _dismiss_toasts(self):
        self.toasts.dismiss_all()
        self.review_toasts.dismiss_all()

    def _toast(self, text):
        self._dismiss_toasts()  # thông báo mới hiện ngay, không xếp hàng sau cái cũ
        self._toast_area().add_toast(Adw.Toast(title=text, use_markup=False))

    def _offer_undo(self, what):
        self._dismiss_toasts()
        toast = Adw.Toast(
            title=f"Đã xóa {what}", button_label="Hoàn tác", use_markup=False, timeout=6
        )
        toast.connect("button-clicked", lambda *_: self.undo())
        self._toast_area().add_toast(toast)

    def _on_close(self, *_):
        if self._cancel:
            self._cancel.set()
        self._work.shutdown(wait=False, cancel_futures=True)
        self._trash_work.shutdown(wait=False)  # để thao tác xóa dở chạy nốt
        return False
