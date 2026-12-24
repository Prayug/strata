"""Job bodies executed inside worker processes."""
from __future__ import annotations

import json
from datetime import date

from strata.api import db
from strata.api.results import dumps, run_dir, save_backtest
from strata.config import get_settings


def _remove_upload(path: str | None) -> None:
    """An uploaded file (POST /api/data/import) is a copy kept in cache/uploads only for its import job: removed when the job ends,
    well or not. Only a file in that folder is ever removed: the job's path is input too (V13, api-db-security-14)."""
    if not path:
        return
    from pathlib import Path
    p, up = Path(path), (get_settings().cache_dir / "uploads").resolve()
    try:
        if p.resolve().parent == up and p.is_file():
            p.unlink()
    except OSError:
        pass


AWAY = "Strata's data folder went away while this was running. Run it again."


def data_folder_back(jobs) -> None:
    """The data folder went away under the running server and is there again (strata.core.instance): it is brought up to date as at
    a start, and what ended meanwhile, which could not be written down then, is recorded."""
    from strata.data.catalog import invalidate
    from strata.data.store import MarketStore
    db.init_db()
    invalidate(MarketStore())
    with jobs.lock:
        here = {*jobs.running, *jobs.cancelling, *(rid for rid, *_ in jobs.pending)}
        ended = [rid for rid, s in jobs.state.items() if s.get("status") in ("queued", "running") and rid not in here]
    for rid in ended:
        row = db.get_run(rid) or {}
        if row.get("status") in ("queued", "running"):
            jobs._closed(rid, AWAY)
        else:  # it had recorded its end; only its last word to the server was lost
            jobs.state[rid] = {**jobs.state[rid], "status": row.get("status") or "error", "message": row.get("message") or ""}
        jobs._publish(rid)


def execute(rid: str, kind: str, payload: dict, progress, should_cancel) -> dict:
    from strata.core import offline as OFF
    if kind in OFF.JOBS or (kind == "nl_eval" and payload.get("llm")):
        OFF.refuse(OFF.JOBS.get(kind, OFF.MODEL_EVALUATION))  # offline mode: before anything is read, least of all a key
    if kind == "backtest":
        from strata.engine.engine import run_backtest
        from strata.engine.models import BacktestConfig
        cfg = BacktestConfig.model_validate(payload["config"])
        res = run_backtest(cfg, progress=lambda i, n, d: progress(i / n, f"session {d} ({i}/{n})"), should_cancel=should_cancel)
        progress(0.99, "computing analytics")
        return save_backtest(rid, res)
    if kind == "portfolio":
        from strata.engine.models import BacktestConfig
        from strata.portfolio.portfolio import run_portfolio
        cfg = BacktestConfig.model_validate(payload["config"])
        combined, analysis = run_portfolio(cfg, progress=progress, should_cancel=should_cancel)
        s = save_backtest(rid, combined, extra={"portfolio": analysis})
        s["portfolio"] = True
        s["naive_net_pnl"] = analysis["naive_sum_equity"][-1] - cfg.capital.initial_capital if analysis["naive_sum_equity"] else None
        return s
    if kind == "optimization":
        from strata.optimize.optimizer import OptimizationConfig, run_optimization
        oc = OptimizationConfig.model_validate(payload["config"])
        out = run_optimization(oc, str(get_settings().data_dir), progress=lambda d, t, label: progress(d / max(t, 1), f"{label.replace('_', ' ')}: {d}/{t}"), should_cancel=should_cancel)
        d = run_dir(rid)
        d.mkdir(parents=True, exist_ok=True)
        (d / "optimization.json").write_text(dumps(out | {"config": oc.model_dump(mode="json")}))
        if payload.get("strategy_id"):
            db.add_trials(payload["strategy_id"], out["n_configs"])
        best = out["configs"][out["best_index"]] if out.get("best_index") is not None else None
        return {"n_configs": out["n_configs"], "objective": out["objective"], "method": out["method"], "validation": out["validation"],
                "best_params": best["params"] if best else None, "best_objective": best["objective"] if best else None,
                "dsr": (out.get("deflated_sharpe") or {}).get("dsr"), "pbo": (out.get("pbo") or {}).get("pbo"), "warnings": len(out["warnings"]),
                "oos_degradation": out.get("oos_degradation"), "synthetic": out.get("synthetic", False)}
    if kind == "entry_timing":
        from strata.optimize.optimizer import Evaluator, apply_params
        cfg = payload["config"]
        path, times = payload["path"], payload["times"]
        cfgs = [apply_params(cfg, {path: t}) for t in times]
        with Evaluator(None, str(get_settings().data_dir), lambda d, t, l: progress(d / max(t, 1), f"{d}/{t} entry times"), should_cancel) as ev:
            ev.total = len(cfgs)
            res = ev.run(cfgs, "entry_timing")
        rows = []
        for t, r in zip(times, res):
            m = r.get("metrics") or {}
            rows.append({"time": t, "ok": r.get("ok"), "error": r.get("error"), **{k: m.get(k) for k in ("trades", "net_pnl", "sharpe", "win_rate", "expectancy", "max_drawdown", "profit_factor")}})
        out = {"rows": rows, "path": path}
        d = run_dir(rid)
        d.mkdir(parents=True, exist_ok=True)
        (d / "entry_timing.json").write_text(dumps(out))
        return {"times": len(times)}
    if kind == "research":
        from strata.research.pipeline import run_pipeline
        return run_pipeline(rid, payload["spec"], progress, should_cancel)
    if kind == "discovery":
        from strata.research.discovery import run_discovery, save_discovery
        return save_discovery(rid, run_discovery(payload["spec"], progress=progress, should_cancel=should_cancel, scope=payload.get("scope"), run_id=rid))
    if kind == "hypothesis":
        from strata.research.hypothesis import run_plan, save_plan_result
        return save_plan_result(rid, run_plan(payload["plan"], scope=payload.get("scope"), progress=progress, should_cancel=should_cancel, run_id=rid))
    if kind == "graph":
        from strata.research import graph as GR
        if payload.get("batch"):
            return GR.save_graph_result(rid, GR.run_batch(payload["batch"], scope=payload.get("scope"), run_id=rid, progress=progress, should_cancel=should_cancel, title=payload.get("title", ""), what=payload.get("what", ""),
                                                          include_holdout=bool(payload.get("include_holdout"))))
        return GR.save_graph_result(rid, GR.run_graph(payload["graph"], scope=payload.get("scope"), run_id=rid, progress=progress, should_cancel=should_cancel))
    if kind == "ml":
        from strata.research import ml as ML
        return ML.save_result(rid, ML.run(payload["spec"], scope=payload.get("scope"), run_id=rid, progress=progress, should_cancel=should_cancel))
    if kind in ("stress", "challenge", "sensitivity"):
        from strata.api.results import load_run_result, load_trades
        from strata.data.store import MarketStore
        target = db.get_run(payload["target"])
        if target is None:
            raise LookupError("the run this analysis refers to no longer exists")
        res = load_run_result(target)
        store = MarketStore()
        data_dir = str(get_settings().data_dir)
        if kind == "stress":
            from strata.research import execution as EX
            ctx = EX.context_for(target, res, store)
            out = EX.run_stress(ctx["config"], data_dir, ctx["quotes_available"], ctx["eod"], progress=progress, should_cancel=should_cancel)
            out["target"] = target["id"]
            out["quality"] = EX.quality(load_trades(target["id"]), res.get("meta") or {}, res.get("diagnostics") or {}, ctx["config"], ctx["eod"])
            return EX.save_stress(rid, out)
        if kind == "challenge":
            from strata.research import challenge as CH
            from strata.research import ledger as LG
            trades = None if target["kind"] == "study" or res.get("kind") == "study" else load_trades(target["id"])
            hold = None
            if payload.get("scope"):
                sym = (res.get("symbol") or ((res.get("config") or {}).get("strategies") or [{}])[0].get("symbol") or "").upper()
                hold = LG.current(payload["scope"], sym) if sym else None
            out = CH.run_challenge(target, res, trades, store, data_dir, int(payload.get("trials") or 1), hold, progress, should_cancel)
            return CH.save_challenge(rid, out)
        from strata.research import ledger as LG
        from strata.research import sensitivity as SN
        cfg = res.get("config")
        if not cfg or "strategies" not in cfg:
            raise ValueError("an option sensitivity map needs a finished option backtest")
        out = SN.option_map(cfg, payload["spec"], data_dir, progress, should_cancel)
        out["target"] = target["id"]
        if payload.get("scope"):
            sym = cfg["strategies"][0]["symbol"]
            LG.record(payload["scope"], sym, [{"kind": "sensitivity", "key": LG.config_key(c["config"]), "label": f"{out['title']}: {c['x']} / {c['y']}", "run_id": rid, "start": cfg.get("start"), "end": cfg.get("end"),
                                              "metric": "expectancy", "value": c.get("expectancy"), "n": c.get("trades")} for c in out["cells"] if c["status"] == "ok"], family=out["title"])
        d = run_dir(rid)
        d.mkdir(parents=True, exist_ok=True)
        (d / "sensitivity.json").write_text(dumps(out))
        return {"sensitivity": True, "cells": len(out["cells"]), "thin": out["summary"]["thin"], "target": target["id"], "title": out["title"]}
    if kind == "collector":
        from strata.collector.service import run_once
        return run_once(progress=progress, should_cancel=should_cancel, trigger=payload.get("trigger", "manual"))
    if kind == "alpaca_validation":
        from strata.data.providers.market import alpaca_validation
        out = alpaca_validation(progress=progress, should_cancel=should_cancel, symbol=payload.get("symbol") or "SPY")
        from strata.data.catalog import invalidate
        invalidate()
        return out
    if kind == "baseline":
        from strata.research import performance as PF
        return PF.run_baseline(payload["run"], progress=progress, should_cancel=should_cancel)
    if kind == "experiment":
        from strata.research import experiment as EXP
        return EXP.save(rid, EXP.run_experiment(payload["payload"], progress=progress, should_cancel=should_cancel))
    if kind == "databento_access":
        from strata.data.catalog import invalidate
        from strata.data.providers import databento as DBN
        rep = DBN.access(symbol=payload.get("symbol") or "SPY", sessions=int(payload.get("sessions") or 20), budget_usd=float(payload.get("budget_usd") or 0.0), progress=progress)
        invalidate()
        return {"status": rep["status"], "verified": rep["verified"], "reason": rep.get("reason"), "spent_usd": rep.get("spent_usd"), "quoted_usd": (rep.get("sample") or {}).get("quoted_usd"), "summary": rep.get("summary")}
    if kind == "hires":
        from strata.engine import hires as H
        rep = H.run_for(payload["target"], settings=payload.get("settings") or {}, progress=progress, should_cancel=should_cancel)
        sm = rep.get("summary") or {}
        return {"target": payload["target"], "status": rep["status"], "reason": rep.get("reason"), "policy": rep["settings"]["exit_policy"], "text": sm.get("text"),
                **{k: sm.get(k) for k in ("positions", "repriced", "entries_not_filled", "not_established", "bar_pnl_repriced", "tick_pnl_repriced", "difference", "exit_reason_changed")}}
    if kind == "alpaca_access":
        from strata.data.providers.access import alpaca_matrix, offline, offline_report
        # V13 (final walk D1): in offline mode no request leaves the computer, not even the four unauthenticated ones
        out = offline_report(payload.get("symbol") or "SPY") if offline() else alpaca_matrix(progress=progress, should_cancel=should_cancel, symbol=payload.get("symbol") or "SPY")
        return {"status": out["status"], "verified": out["verified"], "summary": out["summary"], "requests": len(out["requests"]), "dates": len(out["matrix"])}
    if kind == "usecase":
        from strata.research import usecase as U
        out = U.run(symbol=payload.get("symbol") or "SPY", progress=progress)
        return {"thresholds": [{"threshold_pct": r["threshold_pct"], "qualifying": r["qualifying"], **{k: r["counts"][k] for k in ("priced_by_engine", "priced_by_reference_only", "agree", "disagree", "missing", "no_contract")}} for r in out["thresholds"]]}
    if kind == "nl_eval":
        import json as _json

        from strata.ai import evalset as EV
        from strata.ai.agent import Agent
        from strata.config import get_settings as _settings  # (a plain import here would shadow the module-level name for every other branch)
        from strata.data.store import MarketStore as _Store
        llm = bool(payload.get("llm"))
        progress(0.1, "reading 150 sentences")
        rep = EV.report(Agent(None, _Store()) if llm else Agent(None, _Store(), llm_factory=lambda: None), llm=llm)
        rep["run_at"] = __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(timespec="seconds")
        d = _settings().data_dir / "reports"
        d.mkdir(parents=True, exist_ok=True)
        (d / ("nl_eval_llm.json" if llm else "nl_eval.json")).write_text(_json.dumps(rep, indent=1, default=str))
        return {k: {x: rep[k][x] for x in ("cases", "correct", "flagged", "silent", "accuracy_pct")} for k in ("development", "held_out")}
    if kind == "provider_benchmark":
        from strata.data.providers.bench import benchmark_source
        return benchmark_source(payload["source"], progress=progress, should_cancel=should_cancel)
    if kind == "bulk_import":
        from strata.data.bulk import import_path
        out = import_path(payload["path"], symbol=payload.get("symbol"), fmt=payload.get("format"), tz=payload.get("tz", "America/New_York"), provider=payload.get("provider") or "import", progress=progress, should_cancel=should_cancel)
        from strata.data.catalog import invalidate
        invalidate()
        return out
    if kind == "study":
        from strata.api.results import save_study
        from strata.research.study import run_study
        progress(0.05, "evaluating sessions")
        res = run_study(payload["config"])
        progress(0.95, "saving")
        return save_study(rid, res)
    if kind == "source_ingest":
        from strata.data.providers.sources import get_source
        src = get_source(payload["source"])
        start = date.fromisoformat(payload["start"]) if payload.get("start") else None
        end = date.fromisoformat(payload["end"]) if payload.get("end") else None
        out = src.ingest(payload["dataset"], [x.upper() for x in payload.get("symbols") or []], start, end, progress=progress, should_cancel=should_cancel, force=bool(payload.get("force")))
        from strata.data.catalog import invalidate
        invalidate()
        return out
    if kind == "quickstart":
        from strata.data.providers.sources import quickstart
        out = quickstart([x.upper() for x in payload.get("symbols") or []] or None, progress=progress, should_cancel=should_cancel, intraday=bool(payload.get("intraday", True)))
        from strata.data.catalog import invalidate
        invalidate()
        return out
    if kind == "demo_data":
        from strata.data.store import MarketStore
        from strata.data.synthetic import SyntheticConfig, generate_demo_dataset
        cfg = SyntheticConfig(start=date.fromisoformat(payload.get("start", "2023-01-03")), end=date.fromisoformat(payload.get("end", "2024-12-31")),
                              seed=int(payload.get("seed", 20240101)), option_interval=int(payload.get("interval", 15)))
        nsyms = len(cfg.underlyings)
        state = {"k": 0}

        def prog(sym, i, n):
            k = [u.symbol for u in cfg.underlyings].index(sym)
            progress(0.1 + 0.85 * (k + i / n) / nsyms, f"{sym} chains {i}/{n}")
        progress(0.02, "simulating underlying paths")
        out = generate_demo_dataset(MarketStore(), cfg, log=lambda *a: None, progress=prog)
        from strata.data.catalog import invalidate
        invalidate()
        return out
    if kind == "ingest":
        from strata.data.providers import get_provider
        prov = get_provider(payload["provider"])
        out = prov.ingest(payload["symbol"], date.fromisoformat(payload["start"]), date.fromisoformat(payload["end"]),
                          interval=int(payload.get("interval", 15)), include_options=payload.get("include_options", True), progress=progress, should_cancel=should_cancel)
        from strata.data.catalog import invalidate
        invalidate()
        return out
    if kind == "import":
        from strata.data.importers import import_file
        try:
            out = import_file(payload["path"], payload["kind"], payload.get("symbol"), tz=payload.get("tz", "America/New_York"),
                              column_map=payload.get("column_map") or {}, meta=payload.get("meta") or {}, progress=progress)
        finally:
            _remove_upload(payload.get("path"))
        from strata.data.catalog import invalidate
        invalidate()
        return out
    if kind == "result_fill":
        # V12: fetch the recorded prices a stored backtest's trades were held through and never had, then run its plan again
        from strata.data.fill import run_job
        try:
            return run_job(payload, progress, should_cancel)
        finally:
            from strata.ai.toolagent import close_toolkit
            close_toolkit()
    raise ValueError(f"unknown job kind {kind}")
