"""Đưa file vào Thùng rác và lấy lại. Không có đường nào xóa vĩnh viễn."""

import os
import time

from gi.repository import Gio, GLib


class TrashError(Exception):
    pass


def trash(path):
    try:
        Gio.File.new_for_path(path).trash(None)
    except GLib.Error as error:
        if error.matches(Gio.io_error_quark(), Gio.IOErrorEnum.NOT_SUPPORTED):
            raise TrashError("Ổ đĩa này không có Thùng rác nên ảnh được giữ nguyên") from error
        raise TrashError(f"Không xóa được: {error.message}") from error


def restore(path):
    """Đưa bản bị xóa gần nhất của path về chỗ cũ. Không ghi đè file đang có."""
    if os.path.lexists(path):
        raise TrashError("Chỗ cũ đã có file cùng tên, ảnh vẫn nằm trong Thùng rác")
    item = _find(path)
    if item is None:
        raise TrashError("Không thấy ảnh trong Thùng rác")
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        item.move(Gio.File.new_for_path(path), Gio.FileCopyFlags.NOFOLLOW_SYMLINKS, None, None)
    except (GLib.Error, OSError) as error:
        raise TrashError(f"Không khôi phục được: {getattr(error, 'message', error)}") from error


def _find(path, timeout=3.0):
    # Thùng rác cập nhật danh sách trễ một chút sau khi xóa.
    deadline = time.monotonic() + timeout
    while True:
        item = _find_once(path)
        if item or time.monotonic() > deadline:
            return item
        time.sleep(0.1)


def _find_once(path):
    root = Gio.File.new_for_uri("trash:///")
    try:
        entries = root.enumerate_children(
            "standard::name,trash::orig-path,trash::deletion-date",
            Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS,
            None,
        )
        matches = []
        for info in entries:
            if info.get_attribute_byte_string("trash::orig-path") == path:
                date = info.get_deletion_date()
                matches.append((date.to_unix() if date else 0, info.get_name()))
    except GLib.Error as error:
        raise TrashError(f"Không mở được Thùng rác: {error.message}") from error
    return root.get_child(max(matches)[1]) if matches else None
