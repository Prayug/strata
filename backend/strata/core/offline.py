"""Offline mode, in one place.

STRATA_OFFLINE=1 means: this process asks nothing of any other computer, and looks up no key in order to ask. Two layers, one rule:

  refuse(what)  called by every surface that would ask another computer (a route, a background job, a command, the collector's own
                schedule), first of all: before a key is looked up, before a run is recorded. Raises Offline with one sentence.
  net()         under it, for whatever forgot to ask: a connection of this process to any other computer, and the look-up of
                another computer's name, raise Offline before a packet is sent. It sits below every HTTP library in use (httpx,
                httpx2 under the Anthropic SDK, requests under Databento's), and proxies are switched off, because a proxy of
                this computer would carry the request on. This computer itself (127.0.0.1) stays reachable.

A program that Strata starts (git, pip, uv, pnpm, claude) is under neither: whoever starts one asks refused() first, and
PROGRAMS tells the ones that are started all the same (git compares two commits, pnpm runs the build) to stay on this computer.

A test that puts a stand-in in a provider's place never reaches the net; tests/conftest.py sets `stand_ins`, so that the
surfaces can be exercised with those stand-ins although the suite itself runs offline. Nothing else sets it."""
from __future__ import annotations

import ipaddress
import os
import sys

OFF = ("", "0", "false", "no", "off")  # anything else is on: a switch that keeps things on this computer must not be missed for a spelling
stand_ins = False
_up = False


class Offline(RuntimeError):
    """Refused because this copy is offline. The text is one sentence for the page."""


def _on() -> bool:
    return os.environ.get("STRATA_OFFLINE", "").split("#")[0].strip().strip("\"'").lower() not in OFF  # (.env: 1  # no network)


def offline() -> bool:
    """The switch. Nothing else in Strata reads it."""
    import strata.config  # noqa: F401  (the switch may stand in .env, which is read there: whoever asks first must not miss it)
    return _on()


def refused() -> bool:
    """Would a surface that asks another computer be refused now?"""
    return offline() and not stand_ins


def sentence(what: str, done: str = "was not started") -> str:
    return f"Strata is in offline mode, so {what} {done} and nothing was sent."


def refuse(what: str, done: str = "was not started") -> None:
    if refused():
        raise Offline(sentence(what, done))


# What is refused, by where the owner asks for it. A route or a job kind that reaches a provider belongs in one of these.
ROUTES = {
    ("POST", "/api/data/ingest"): "the download",
    ("POST", "/api/data/sources/plan"): "the size estimate",
    ("POST", "/api/data/sources/ingest"): "the download",
    ("POST", "/api/data/quickstart"): "the download",
    ("GET", "/api/data/verify/{sym}"): "the comparison with another source",
    ("POST", "/api/data/alpaca/test"): "the test of the key",
    ("POST", "/api/data/alpaca/validate"): "the test of the connection",
    ("POST", "/api/data/marketplace/check"): "the live check",
    ("POST", "/api/data/providers/benchmark"): "the live check",
    ("POST", "/api/data/access/databento"): "the Databento check",
    ("POST", "/api/collector/run"): "the collection",
    ("GET", "/api/collector/health"): "the check of the sources",
    ("POST", "/api/backtests/{rid}/hires"): "the execution check",
}
JOBS = {
    "collector": "the collection", "alpaca_validation": "the test of the connection", "databento_access": "the Databento check", "hires": "the execution check",
    "provider_benchmark": "the live check", "source_ingest": "the download", "quickstart": "the download", "ingest": "the download",
}
# asked for with a language model only (payload or query: llm); without one it is worked out here
MODEL_EVALUATION = "the evaluation with a language model"


# told to every program that is started while offline
PROGRAMS = {"GIT_ALLOW_PROTOCOL": "file", "PIP_NO_INDEX": "1", "UV_OFFLINE": "1", "npm_config_offline": "true", "npm_config_manage_package_manager_versions": "false", "COREPACK_ENABLE_NETWORK": "0"}


def here(host) -> bool:
    """Is this the computer itself (or no address at all, as a server that listens gives it)?"""
    if host is None:
        return True
    h = (host.decode("ascii", "replace") if isinstance(host, (bytes, bytearray)) else str(host)).strip("[]").split("%")[0].rstrip(".").lower()
    if h in ("", "localhost") or h.endswith(".localhost"):
        return True
    try:
        ip = ipaddress.ip_address(h)
    except ValueError:
        return False
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return ip.is_loopback or ip.is_unspecified


_NAMES = frozenset({"socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr", "socket.getnameinfo"})  # gethostbyname_ex reports as gethostbyname
_SENDS = frozenset({"socket.connect", "socket.sendto", "socket.sendmsg"})


def _hook(event: str, args: tuple, _sends=_SENDS, _names=_NAMES) -> None:
    # (the names are bound here: this is still called while the interpreter closes, when a module's own names may be gone)
    if event in _sends:
        to = args[1] if len(args) > 1 else None
        host = to[0] if isinstance(to, tuple) and to else None  # a path (a pipe between two of our own processes) is not a computer
    elif event in _names:
        host = args[0][0] if args and isinstance(args[0], tuple) and args[0] else args[0] if args else None
    else:
        return
    if _on() and not here(host):
        e = Offline("Strata is in offline mode, so a connection to another computer was refused and nothing was sent.")
        e.add_note(f"The other computer: {host.decode('ascii', 'replace') if isinstance(host, (bytes, bytearray)) else host}")  # in a traceback, not on a page
        raise e


def net() -> None:
    """Put the net up in this process if it is offline. It stays up, and whether it refuses is asked again at every connection."""
    global _up
    if not _on():
        return
    os.environ["NO_PROXY"] = os.environ["no_proxy"] = "*"
    if not _up:
        _up = True
        sys.addaudithook(_hook)
