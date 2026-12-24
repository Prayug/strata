"""How much of this computer the calculations may use: one rule, for the application, the assistant's tool server and the command line.

A backtest works on one core and holds up to about 1 GB. Half the cores run them at once, four at most, and only on a computer with 16 GB
of memory or more: the other half stays with the person at the computer. Before a batch starts, `memory_left` is asked too (Pool.at_once).

Nothing of Strata is imported here: the tool server reads this before it has sealed its environment."""
from __future__ import annotations

import os
import sys

GB = 1024 ** 3
MOST = 4
SHORT_OF_MEMORY = 20  # percent of the memory still free, by the system's own count, under which a batch keeps to two workers


def memory_bytes() -> int | None:
    """The computer's physical memory, or None when the system does not say."""
    try:
        n = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (AttributeError, ValueError, OSError):
        return None
    return n if n > 0 else None


def default_workers(memory: int | None = None, cores: int | None = None) -> int:
    """Calculations at once when nobody says otherwise. A machine sold as 16 GB may report a little less, so 15.5 GB counts as 16."""
    m = memory_bytes() if memory is None else memory
    n = os.cpu_count() or 2 if cores is None else cores
    return min(MOST, max(2, n // 2)) if m is not None and m >= 15.5 * GB else 2


def memory_left() -> float | None:
    """Percent of the memory that programs can still get without pushing others out, as the system itself counts it; None when it does not say."""
    try:
        if sys.platform == "darwin":
            import ctypes
            level, size = ctypes.c_int(0), ctypes.c_size_t(ctypes.sizeof(ctypes.c_int))
            if ctypes.CDLL(None).sysctlbyname(b"kern.memorystatus_level", ctypes.byref(level), ctypes.byref(size), None, 0) != 0:
                return None
            return float(level.value) if 0 <= level.value <= 100 else None
        with open("/proc/meminfo") as f:
            said = {k: int(v.split()[0]) for k, v in (line.split(":", 1) for line in f) if v.split()}
        return 100.0 * said["MemAvailable"] / said["MemTotal"]
    except (OSError, AttributeError, KeyError, ValueError, ZeroDivisionError):
        return None
