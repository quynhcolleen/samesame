"""Quét thư mục trên nhiều nhân CPU. Gọi từ một luồng nền."""

import multiprocessing
import os
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool
from typing import NamedTuple

from . import fingerprint, matcher
from .loader import EXTENSIONS

_BATCH = 4


class Cancelled(Exception):
    pass


class Result(NamedTuple):
    images: list
    pairs: list
    failed: list  # đường dẫn các ảnh không đọc được


def find_images(folder, recursive=True):
    """Đường dẫn các ảnh. Bỏ qua mục ẩn, symlink, và hard link lặp lại của cùng một file."""
    found, seen, stack = [], set(), [os.path.abspath(folder)]
    root = stack[0]
    while stack:
        current = stack.pop()
        try:
            entries = list(os.scandir(current))
        except OSError:
            if current == root:
                raise
            continue
        for entry in entries:
            if entry.name.startswith("."):
                continue
            try:
                if entry.is_dir(follow_symlinks=False):
                    if recursive:
                        stack.append(entry.path)
                elif (
                    entry.is_file(follow_symlinks=False)
                    and os.path.splitext(entry.name)[1].lower() in EXTENSIONS
                ):
                    stat = entry.stat(follow_symlinks=False)
                    if (stat.st_dev, stat.st_ino) not in seen:
                        seen.add((stat.st_dev, stat.st_ino))
                        found.append(entry.path)
            except OSError:
                continue
    return sorted(found)


def scan(folder, recursive=True, progress=lambda phase, done, total: None, cancel=None):
    """progress(phase, done, total) với phase là "read" hoặc "match". cancel: threading.Event."""

    def check():
        if cancel is not None and cancel.is_set():
            raise Cancelled

    paths = find_images(folder, recursive)
    check()
    images, failed = _read_all(paths, progress, check)
    images.sort(key=lambda im: im.path)
    return Result(images, _match_all(images, progress, check), sorted(failed))


def _pool(workers):
    # Không dùng fork: tiến trình cha đang chạy GTK nhiều luồng nên fork có thể treo.
    return ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context("forkserver"))


def _workers():
    return max(1, (os.process_cpu_count() or 2) - 1)


def _read_batch(paths):
    out = []
    for path in paths:
        try:
            out.append((path, fingerprint.compute(path)))
        except Exception:
            out.append((path, None))
    return out


def _run(pool, function, jobs, check):
    """Chạy các job, trả về kết quả ngay khi xong; hủy được giữa chừng."""
    pending = {pool.submit(function, *job) for job in jobs}
    try:
        while pending:
            done, pending = wait(pending, timeout=0.1, return_when=FIRST_COMPLETED)
            check()
            for future in done:
                yield future.result()
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def _read_all(paths, progress, check):
    images, failed, remaining = [], [], dict.fromkeys(paths)

    def collect(results):
        for batch in results:
            for path, fp in batch:
                del remaining[path]
                images.append(fp) if fp else failed.append(path)
            progress("read", len(paths) - len(remaining), len(paths))

    progress("read", 0, len(paths))
    if not paths:
        return images, failed
    jobs = [(paths[i : i + _BATCH],) for i in range(0, len(paths), _BATCH)]
    try:
        collect(_run(_pool(_workers()), _read_batch, jobs, check))
    except BrokenProcessPool:
        # Một ảnh hỏng làm sập cả tiến trình giải mã. Đọc lại phần còn thiếu từng
        # ảnh một để chỉ loại đúng ảnh gây lỗi.
        for path in list(remaining):
            try:
                collect(_run(_pool(1), _read_batch, [([path],)], check))
            except BrokenProcessPool:
                collect([[(path, None)]])
    return images, failed


def _match_all(images, progress, check):
    n = len(images)
    if n < 2:
        return []
    phashes = [im.phash for im in images]
    if n < 1500:
        chunks = [matcher.candidates(phashes, 0, 1)]
        steps = 1
    else:
        steps = _workers() * 4
        chunks = _run(
            _pool(_workers()), matcher.candidates, [(phashes, s, steps) for s in range(steps)], check
        )
    pairs = []
    progress("match", 0, steps)
    for done, chunk in enumerate(chunks, 1):
        for i, j in chunk:
            pair = matcher.compare(i, j, images[i], images[j])
            if pair:
                pairs.append(pair)
        check()
        progress("match", done, steps)
    return sorted(pairs)
