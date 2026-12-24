"""Submitting backtests and market studies to the job system, with result caching.

A run is reused only when its configuration, the versions of every dataset it reads, the
event calendar, the engine version and the calculation code (in a development tree) are all identical. Shared by the REST API and the
AI research agent so both go through exactly the same execution path.
"""
from __future__ import annotations

import hashlib
import json

from strata.api import db
from strata.api.results import has_result_files
from strata.config import ENGINE_VERSION

STUDY_OUTPUT = "paths-1"
from strata.data.store import MarketStore
from strata.engine.models import BacktestConfig


def _code() -> str:
    """V13 (macos-app-1, w2-M P8): the calculation sources' fingerprint, the one plan results carry in their ids
    (plan/toolkit.code_fingerprint), so a cached run is reused only by the code that calculated it. ENGINE_VERSION is not moved
    for every change to those sources. "" outside a git checkout (ENGINE_VERSION alone), so a packaged build's keys are unchanged."""
    from strata.plan.toolkit import code_fingerprint
    code = code_fingerprint()
    return f"|code {code}" if code else ""


def backtest_cache_key(cfg: BacktestConfig, store: MarketStore | None = None) -> tuple[str, dict, bool]:
    s = store or MarketStore()
    syms = {x.symbol for x in cfg.strategies}
    for x in cfg.strategies:
        m = s.symbol_meta(x.symbol)
        if x.vol_symbol or m.vol_index:
            syms.add(x.vol_symbol or m.vol_index)
        syms |= x.symbols()
    vers = {k: s.dataset_version(k) for k in sorted(syms)}
    synthetic = any(s.is_synthetic(k) for k in syms)
    h = hashlib.sha256((cfg.canonical_json() + json.dumps(vers, sort_keys=True) + s.events_version() + ENGINE_VERSION + _code()).encode()).hexdigest()[:24]
    return h, vers, synthetic


def launch_backtest(jobs, cfg: BacktestConfig, name: str = "", strategy_id: str | None = None, force: bool = False) -> dict:
    key, vers, synth = backtest_cache_key(cfg)
    if not force:
        hit = db.find_cached(key)
        if hit and has_result_files(hit):
            return {"id": hit["id"], "cached": True}
    name = name or cfg.label or " + ".join(s.name for s in cfg.strategies)
    rid = db.create_run("backtest", name, cfg.model_dump(mode="json"), strategy_id, key, cfg.config_hash(), vers, ENGINE_VERSION, synth)
    jobs.submit(rid, "backtest", {"config": cfg.model_dump(mode="json")})
    return {"id": rid, "cached": False}


def launch_study(jobs, cfg, name: str = "", force: bool = False) -> dict:
    from strata.research.study import StudyConfig
    cfg = cfg if isinstance(cfg, StudyConfig) else StudyConfig.model_validate(cfg)
    s = MarketStore()
    meta = s.symbol_meta(cfg.symbol)
    syms = {cfg.symbol} | ({meta.vol_index} if meta.vol_index else set())
    from strata.engine.conditions import extra_symbols
    syms |= set(extra_symbols(cfg.condition))
    vers = {k: s.dataset_version(k) for k in sorted(syms)}
    body = json.dumps(cfg.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    # STUDY_OUTPUT changes when a study's stored result gains fields (V8: the price paths behind movement answers), so that a
    # result computed before is not reused without them; the measured outcomes themselves are unchanged
    key = hashlib.sha256(("study" + body + json.dumps(vers, sort_keys=True) + s.events_version() + ENGINE_VERSION + STUDY_OUTPUT + _code()).encode()).hexdigest()[:24]
    if not force:
        hit = db.find_cached(key)
        if hit and has_result_files(hit):
            return {"id": hit["id"], "cached": True}
    rid = db.create_run("study", name or cfg.label or f"{cfg.symbol} market study", cfg.model_dump(mode="json"), None, key,
                        hashlib.sha256(body.encode()).hexdigest()[:16], vers, ENGINE_VERSION, bool(s.is_synthetic(cfg.symbol)))
    jobs.submit(rid, "study", {"config": cfg.model_dump(mode="json")})
    return {"id": rid, "cached": False}


def research_request(config: dict, name: str = "") -> dict:
    """The request a stored options run of the older notebook was made with, put together again from its record (`launch_research` keeps it there in these parts).
    Its dates are part of the request and not of the rules, so the rules alone are no backtest that could be run (V14: "Re-run" said "3 validation errors")."""
    rules, asked = {k: v for k, v in config.items() if k != "_research"}, config["_research"]
    return {"kind": "options", "mode": asked.get("mode"), "study": None, "backtest": rules, "requested": asked.get("requested"), "approvals": asked.get("approvals"),
            "provider": asked.get("provider"), "symbol": rules["strategies"][0]["symbol"], "label": name, "interpretation": {"detail": "the rules of a stored run, run again"}}


def launch_research(jobs, spec: dict, name: str = "", force: bool = False) -> dict:
    """Submit a research pipeline run (coverage -> free acquisition -> signals -> selective
    option data -> simulation -> report). The run is stored under the kind of its result
    ("study" or "backtest") so every results view can open it."""
    from strata.research.pipeline import fingerprint
    s = MarketStore()
    kind = "study" if spec["kind"] == "study" else "backtest"
    key = fingerprint(spec, s)
    if _code():
        key = hashlib.sha256((key + _code()).encode()).hexdigest()[:24]
    if not force:
        hit = db.find_cached(key)
        if hit and (hit.get("summary") or {}).get("outcome") == "completed" and has_result_files(hit):
            return {"id": hit["id"], "cached": True}
    cfg = spec["study"] if kind == "study" else spec["backtest"]
    sym = (cfg.get("symbol") if kind == "study" else cfg["strategies"][0]["symbol"])
    body = json.dumps(cfg, sort_keys=True, separators=(",", ":"), default=str)
    rid = db.create_run(kind, name or spec.get("label") or f"{sym} research", {**cfg, "_research": {k: spec.get(k) for k in ("mode", "requested", "approvals", "provider")}}, None, None,
                        hashlib.sha256(body.encode()).hexdigest()[:16], {}, ENGINE_VERSION, bool(s.is_synthetic(sym)))
    jobs.submit(rid, "research", {"spec": spec})
    return {"id": rid, "cached": False}
