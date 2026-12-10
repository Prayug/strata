"""Knowing that the server is stopping, so that a response which never ends by itself ends then.

A server-sent-events response stays open for as long as its page is open. The web server, asked to stop (Ctrl+C, or a
reload after a source file changed), waits for open connections to finish, so one open page would keep it from ever
stopping: the application would hang on every reload. Each endless response therefore looks at `stopping()` between
events and returns when it is true.

The server installs its own handlers for SIGINT and SIGTERM when it starts serving, after the application has been
imported. `hook()` is called from inside a request (so: after that) and chains onto whatever handler is installed then: the
flag is set first, the server's own handler runs as before.
"""
from __future__ import annotations

import signal
import threading

_stopping = threading.Event()
_hooked = False
_lock = threading.Lock()


def stopping() -> bool:
    """Has the server been asked to stop?"""
    return _stopping.is_set()


def mark() -> None:
    """Say that the server is stopping (the signal handlers call this; a lifespan shutdown may too)."""
    _stopping.set()


def started() -> None:
    """An application that starts is not stopping. In a server this changes nothing (its process is new); it matters where
    one process opens and closes the application several times, as the tests do."""
    _stopping.clear()


def hook() -> bool:
    """Chain onto the handlers installed for SIGINT and SIGTERM. Only the main thread can do it; anywhere else this does
    nothing and returns False, and the callers' own time limits remain the protection. Safe to call on every request."""
    global _hooked
    if _hooked:
        return True
    if threading.current_thread() is not threading.main_thread():
        return False
    with _lock:
        if _hooked:
            return True
        for sig in (signal.SIGINT, signal.SIGTERM):
            previous = signal.getsignal(sig)
            if previous in (signal.SIG_IGN, signal.SIG_DFL, None) or previous is signal.default_int_handler:
                continue  # no server has installed a handler here (a test, a script): leave the process's own behaviour alone

            def handler(signum, frame, previous=previous):
                _stopping.set()
                if callable(previous):
                    previous(signum, frame)

            try:
                signal.signal(sig, handler)
            except (ValueError, OSError):
                return False
        _hooked = True
    return True
