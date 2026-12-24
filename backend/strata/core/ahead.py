"""V14 performance: reading ahead. While one session is worked on, two threads read the next ones (a file is read and decoded outside Python's lock).
Only WHEN something is read changes, never what: what is handed over is the answer of the same call. Holds no market rule, so the engine and the
audit may both use it; each brings its own reading."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

NOT_READ = object()  # not asked for beforehand, asked for differently, or failed: the caller reads it itself (and meets the error itself)


class Ahead:
    """`read(*args)` for `asks` = [(key, args)] in the order in which they will be wanted. At most WINDOW answers are held or being made."""
    WINDOW, THREADS = 12, 2

    def __init__(self, read, asks: list[tuple]):
        self.read, self.asks, self.next, self.out = read, asks, 0, {}
        self.at = {k: i for i, (k, _) in enumerate(asks)}
        self.pool = ThreadPoolExecutor(self.THREADS, thread_name_prefix="strata-read")
        self._fill()

    def _fill(self) -> None:
        while self.next < len(self.asks) and len(self.out) < self.WINDOW:
            self.out[self.next] = self.pool.submit(self.read, *self.asks[self.next][1])
            self.next += 1

    def get(self, key, args: tuple):
        i = self.at.get(key)
        if i is None:
            return NOT_READ
        got = self.out.pop(i, None)
        for j in [j for j in self.out if j < i]:  # passed over: not wanted any more
            self.out.pop(j).cancel()
        self.next = max(self.next, i + 1)
        self._fill()
        if got is None or self.asks[i][1] != args:
            return NOT_READ
        try:
            return got.result()
        except Exception:  # noqa: BLE001
            return NOT_READ

    def close(self) -> None:
        self.asks, self.out = [], {}
        self.pool.shutdown(wait=False, cancel_futures=True)
