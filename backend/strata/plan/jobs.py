"""What a calculation worker can be asked to do. Plain data in, plain data out, so that a job can cross a process boundary.

Each job takes the plan as JSON (already checked by the caller, checked again here: a worker trusts nothing it is sent) and
the folder of the market store. The store is opened for reading; no job writes into it.
"""
from __future__ import annotations

import os
import time
import traceback
from pathlib import Path

from pydantic import ValidationError

from strata.plan import schema as S
from strata.plan import validate as V

_STORES: dict = {}


def _store(root: str | None):
    from strata.data.store import MarketStore
    key = root or ""
    if key not in _STORES:
        _STORES[key] = MarketStore(Path(root)) if root else MarketStore()
    return _STORES[key]


def describe(e: BaseException) -> dict:
    from strata.plan.worker import JobError
    if isinstance(e, JobError):
        return {"kind": e.kind, "message": e.message, "problems": e.problems}
    if isinstance(e, V.PlanError):
        return {"kind": "invalid_plan", "message": str(e), "problems": [{"path": p.path, "message": p.message} for p in e.problems]}
    if isinstance(e, ValidationError):
        return {"kind": "invalid_plan", "message": "the plan is not valid", "problems": [{"path": ".".join(str(x) for x in err["loc"]), "message": err["msg"]} for err in e.errors()[:20]]}
    if isinstance(e, MemoryError):
        return {"kind": "memory", "message": "The calculation ran out of memory and was stopped."}
    if isinstance(e, (FileNotFoundError, LookupError)) and not isinstance(e, (KeyError, IndexError)):
        return {"kind": "unsupported", "message": str(e)}
    from strata.core import disk
    if words := disk.said(e):
        return {"kind": "disk", "message": words}
    tail = traceback.format_exception_only(type(e), e)[-1].strip()
    where = traceback.extract_tb(e.__traceback__)[-1] if e.__traceback__ else None
    return {"kind": "internal", "message": f"The calculation failed inside Strata ({tail}{f' at {Path(where.filename).name}:{where.lineno}' if where else ''}). This is a defect, not a result."}


def study(payload: dict, store) -> dict:
    """A study plan, calculated twice and compared. Returns the whole result, raw lists included."""
    from strata.plan import result
    plan = S.Study.model_validate(payload["plan"])
    return result.run_study(plan, store)


def rows(payload: dict, store) -> dict:
    """The observations behind a study, one row for every session of its period: calculated twice like any other plan."""
    from strata.plan import agree, recheck
    from strata.plan import study as first
    plan = S.Study.model_validate(payload["plan"])
    V.require(plan)
    a = first.calculate(plan, store)
    b = recheck.calculate(plan, store)
    verdict = agree.compare(a, b)
    from strata.plan.result import no_negative_zero
    return {"agree": verdict["agree"], "differences": verdict["differences"][:5], "measure": no_negative_zero(a.get("measure")), "sessions": a.get("sessions")}


def backtest(payload: dict, store) -> dict:
    """A backtest plan: entry moments calculated twice, compiled, read back, run on the engine in memory, audited against
    the plan. Returns the whole record, trades included. Nothing is written to the store or the application's database."""
    from strata.plan import backtest as runner
    plan = S.Backtest.model_validate(payload["plan"])
    return runner.run(plan, store)


def sleep(payload: dict, store) -> dict:  # only for the tests of the limits
    if os.environ.get("STRATA_PLAN_TEST_JOBS") != "1":
        raise LookupError("no such job")
    time.sleep(float(payload.get("seconds", 1)))
    return {"slept": payload.get("seconds", 1)}


def allocate(payload: dict, store) -> dict:  # only for the tests of the limits
    if os.environ.get("STRATA_PLAN_TEST_JOBS") != "1":
        raise LookupError("no such job")
    held = []
    for _ in range(int(payload.get("mb", 100)) // 10):
        held.append(bytearray(os.urandom(1024)) * (10 * 1024))
        time.sleep(0.01)
    return {"held_mb": len(held) * 10}


def environment(payload: dict, store) -> dict:  # only for the tests of the limits
    if os.environ.get("STRATA_PLAN_TEST_JOBS") != "1":
        raise LookupError("no such job")
    from strata.plan.worker import KEEP, SECRET_NAME
    return {"secret_names": sorted(k for k in os.environ if SECRET_NAME.search(k) and k not in KEEP), "offline": os.environ.get("STRATA_OFFLINE")}


def futures(payload: dict, store) -> dict:
    """A futures plan (V13, hook P2): calculated twice by strata.futures.run, which returns the whole record."""
    from strata.futures import run as _fr
    return _fr.job(payload, store)


def ready(payload: dict, store) -> dict:
    """Load what a backtest needs: the modules and the compiled price functions (read from numba's store on their first use). Calculates nothing."""
    import numpy as np

    from strata.core import pricing as pr
    from strata.engine import engine  # noqa: F401
    from strata.plan import audit, backtest, result, stats  # noqa: F401
    one, yes = np.ones(1), np.ones(1, bool)
    pr.bs_greeks_serial(one, one, one, 0.04, 0.0, pr.implied_vol_serial(one * 0.4, one, one, one, 0.04, 0.0, yes), yes)
    pr.bs_greeks_scalar(1.0, 1.0, 1.0, 0.04, 0.0, pr.implied_vol_scalar(0.4, 1.0, 1.0, 1.0, 0.04, 0.0, True), True)
    stats._t_quantile(0.975, 9)
    return {"ready": True}


JOBS = {"ready": ready, "study": study, "rows": rows, "backtest": backtest, "sleep": sleep, "allocate": allocate, "environment": environment,
        "futures_study": futures, "futures_backtest": futures}


def run(name: str, payload: dict, root: str | None):
    fn = JOBS.get(name)
    if fn is None:
        raise LookupError(f"no such job: {name}")
    return fn(payload, _store(root))
