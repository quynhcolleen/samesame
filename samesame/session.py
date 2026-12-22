"""Trạng thái khi người dùng đi qua từng nhóm ảnh. Không đụng tới giao diện hay ổ đĩa."""

from . import matcher


class Step:
    """Một lần người dùng xử lý xong (hoặc xóa dở) một nhóm."""

    def __init__(self, group, deleted, complete):
        self.group = group
        self.deleted = deleted  # chỉ số các ảnh đã vào Thùng rác
        self.complete = complete  # False: có ảnh không xóa được nên nhóm vẫn còn để xem


class Session:
    def __init__(self, images, pairs, threshold=matcher.DEFAULT):
        self.images = images
        self.threshold = threshold
        self._pairs = pairs
        self._decided = set()  # các cặp đã xem xong
        self._gone = set()  # ảnh đã xóa hoặc không còn trên đĩa
        self._trashed = {}  # ảnh app đã đưa vào Thùng rác (dict để giữ thứ tự)
        self._steps = []
        self._refresh()

    def _refresh(self, focus=()):
        """Tính lại các nhóm còn phải xem; nhóm chứa một cặp trong focus lên đầu."""
        pending = [
            p for p in self._pairs
            if p[:2] not in self._decided and p.a not in self._gone and p.b not in self._gone
        ]
        self.groups = matcher.order(self.images, pending, self.threshold)
        focus = {p[:2] for p in focus}
        for i, group in enumerate(self.groups):
            if any(p[:2] in focus for p in group.pairs):
                self.groups.insert(0, self.groups.pop(i))
                break

    # --- đọc trạng thái ---

    @property
    def current(self):
        return self.groups[0] if self.groups else None

    @property
    def done(self):
        """Số nhóm đã xem, tính theo mức giống hiện tại."""
        return sum(step.complete and self._relevant(step) for step in self._steps)

    @property
    def total(self):
        return self.done + len(self.groups)

    @property
    def deleted(self):
        return [self.images[i] for i in self._trashed]

    @property
    def last_step(self):
        """Bước mà Quay lại sẽ mở lại, None nếu không có."""
        return next((s for s in reversed(self._steps) if self._can_reopen(s)), None)

    @property
    def last_deletion(self):
        return next((s for s in reversed(self._steps) if s.deleted), None)

    def _relevant(self, step):
        return bool(step.deleted) or any(p.score >= self.threshold for p in step.group.pairs)

    def _can_reopen(self, step):
        return bool(step.deleted) or any(
            p.score >= self.threshold and p.a not in self._gone and p.b not in self._gone
            for p in step.group.pairs
        )

    # --- hành động ---

    def set_threshold(self, threshold):
        """Lọc lại danh sách; giữ nguyên nhóm đang xem nếu nó vẫn đạt ngưỡng."""
        self.threshold = threshold
        self._refresh(self.current.pairs if self.current else ())

    def finish(self, deleted=(), complete=True):
        """Xong nhóm hiện tại: deleted đã vào Thùng rác, các ảnh còn lại được giữ."""
        group, deleted = self.current, list(deleted)
        if not group or not (complete or deleted):
            return
        self._steps.append(Step(group, deleted, complete))
        self._gone.update(deleted)
        self._trashed.update(dict.fromkeys(deleted))
        if complete:
            self._decided.update(p[:2] for p in group.pairs)
        self._refresh(() if complete else group.pairs)

    def reopen(self, step, restored=()):
        """Mở lại một bước; restored là các ảnh đã lấy lại được từ Thùng rác."""
        self._steps.remove(step)
        self._gone.difference_update(restored)
        for image in restored:
            self._trashed.pop(image, None)
        if step.complete:
            self._decided.difference_update(p[:2] for p in step.group.pairs)
        self._refresh(step.group.pairs)

    def mark_missing(self, images):
        """Ảnh đã bị chương trình khác xóa hoặc dời đi."""
        self._gone.update(images)
        self._refresh(self.current.pairs if self.current else ())
