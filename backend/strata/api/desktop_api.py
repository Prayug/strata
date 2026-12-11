"""V12.1 routes for the Mac application (macos/) and the Status page.

  GET /api/desktop    which process answers and whether the application started it; what happens to the engine and to the
                      collection of historical data when Strata is closed, in sentences; what is running right now (so
                      that Quit and Restart can ask before they end it); and whether Strata's files changed after this
                      server started (`code`, V13)

Nothing here starts, stops or changes anything. The choice itself is the setting `app.when_closed` (PUT /api/settings).
"""
from __future__ import annotations

import os
import sys

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from strata.api.research_api import J
from strata.desktop import engine_code_state, remember_engine_code

router = APIRouter()

# The fingerprint of the code this server loaded, taken as the server starts (this module is imported with the routes) and
# inherited by every worker and tool server it starts; see strata.desktop.code_check (V13, macos-app-1).
remember_engine_code()

CHOICES = ("stop", "keep")
LABELS = {"stop": "Stop when I quit Strata", "keep": "Keep collecting after I quit Strata"}


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def applies() -> bool:
    """Whether the Mac application's choice can concern this server: one running on a Mac, outside a container. A server
    in Docker, on Linux or on Windows is never started or stopped by the Mac application."""
    from strata.core import instance
    return sys.platform == "darwin" and not instance.in_container()


def when_closed() -> dict:
    """What closing Strata does, said for the state this copy is in. Read by the Status page and by the application's Quit.
    `applies` says whether the choice means anything here (see applies()); where it does not, no sentence speaks of the Mac
    application, of the choice or of a terminal."""
    from strata.api.settings import get_setting
    from strata.collector import service
    raw = str(get_setting("app.when_closed") or "").strip().lower()
    value = raw if raw in CHOICES else "stop"
    mac = applies()
    desktop = mac and os.environ.get("STRATA_DESKTOP") == "1"
    inside = os.environ.get("STRATA_COLLECTOR", "1") != "0"  # "0": a separate process (`strata collect --daemon`) collects
    try:
        cfg = service.load_config()
        enabled = bool(cfg.get("enabled"))
        offline = service.offline_note(cfg=cfg)
    except Exception:  # noqa: BLE001  (a data folder with no settings table yet)
        enabled, offline = False, service.OFFLINE
    if not enabled:
        collecting = "The collector is switched off, so nothing is collected by itself, whether Strata is open or closed."
    elif not inside:
        collecting = ("The collector is switched on. It does not run inside this server: a separate collector process (such as "
                      "strata collect --daemon) collects once after each market close, so it works only while that process is "
                      "running. " + offline)
    elif mac:
        collecting = ("The collector is switched on. It runs inside Strata's engine, once after each market close, so it works only "
                      "while the engine is running. " + offline)
    else:
        collecting = ("The collector is switched on. It runs inside this server, once after each market close, so it works only "
                      "while the server is running. " + offline)
    if desktop:
        engine = ("Quitting Strata stops its engine: nothing runs in the background until Strata is opened again." if value == "stop"
                  else "Quitting Strata closes the window and leaves the engine running in the background"
                       + (", so the collector keeps its schedule" if inside else "") + ". The engine still ends when you log out or "
                       "restart the Mac, and it does nothing while the Mac sleeps. Nothing starts it again by itself: opening Strata does.")
    elif mac:
        engine = ("This copy of Strata was started outside the Mac application (from a terminal), so it runs until it is stopped there. "
                  "The choice below applies to an engine the application starts.")
    else:
        engine = ("This copy of Strata runs as a server: it runs until that server is stopped, and the collector works while "
                  + ("that server is running." if inside else "a separate collector process, such as strata collect --daemon, is running."))
    ask = None
    if desktop and inside and enabled and raw not in CHOICES:  # with the collector outside, quitting does not touch collection
        ask = {"title": "Keep collecting historical data while Strata is closed?",
               "text": ("The collector is switched on. It runs inside Strata, so it stops when Strata quits. " + offline
                        + " If you keep it running, Strata's engine stays in the background after you quit (until you log out or "
                          "restart the Mac). You can change this later on Strata's Status page."),
               "keep": "Keep Collecting", "stop": "Stop When I Quit"}
    return {"value": value, "chosen": raw in CHOICES, "options": [{"value": c, "label": LABELS[c]} for c in CHOICES],
            "collector_enabled": enabled, "engine": engine, "collecting": collecting, "ask": ask, "applies": mac}


def activity() -> dict:
    """What would be cut short if the engine stopped now."""
    from strata.api import app as A
    jobs = A.jobs.active() if A.jobs is not None else []
    collecting = sum(1 for j in jobs if j.get("kind") == "collector")
    calc = len(jobs) - collecting
    try:
        from strata.ai import claude_code
        answers = claude_code.running_count()
    except Exception:  # noqa: BLE001
        answers = 0
    parts = []
    if answers:
        parts.append(f"{_plural(answers, 'question is', 'questions are')} still being answered")
    if calc:
        parts.append(f"{_plural(calc, 'calculation is', 'calculations are')} still running")
    if collecting:
        parts.append("historical data is being collected")
    sentence = ""
    if parts:
        sentence = (parts[0][0].upper() + parts[0][1:] + ("" if len(parts) == 1 else ", and " + " and ".join(parts[1:]))
                    + ". Stopping Strata now ends " + ("it" if len(parts) == 1 and (answers + calc + collecting) == 1 else "them") + ".")
    return {"answers": answers, "calculations": calc, "collecting": bool(collecting), "busy": bool(parts), "sentence": sentence}


@router.get("/api/desktop")
def desktop() -> JSONResponse:
    from strata.api import app as A
    return J({"desktop": os.environ.get("STRATA_DESKTOP") == "1", "platform": sys.platform, "pid": os.getpid(), "started": A.STARTED,
              "when_closed": when_closed(), "activity": activity(), "code": engine_code_state()})
