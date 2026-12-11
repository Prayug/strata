"""V13 fixes (data-time-1, -11, -12): what a stored result's id and every cache key say about the stored data must change when the
data change, also before the change is committed to a manifest, also when the change is a session mark, a contract list, a
derived series or a recorded split, and also when a file is rewritten within the same second at the same size.

Every store here is a temporary one holding SYNTHETIC prices."""
from __future__ import annotations

import json
import os
from datetime import date, timedelta

import numpy as np
import polars as pl
import pytest

from strata.core import calendar as cal
from strata.data.store import MarketStore, SymbolMeta
from strata.plan import toolkit as T
from strata.plan.worker import Inline

SYM = "AUDC"
DAYS = [d for d in (date(2024, 1, 2) + timedelta(days=i) for i in range(120)) if cal.is_trading_day(d)][:60]


def _daily(close: np.ndarray) -> pl.DataFrame:
    o = np.full(len(DAYS), 100.0)
    return pl.DataFrame({"date": DAYS, "open": o, "high": np.maximum(o, close) + 0.5, "low": np.minimum(o, close) - 0.5, "close": close,
                         "volume": np.full(len(DAYS), 1e6)})


@pytest.fixture
def st(tmp_path) -> MarketStore:
    s = MarketStore(tmp_path / "market")
    s.upsert_symbol(SymbolMeta(symbol=SYM, name="synthetic fixture", has_options=False))
    s.write_daily(SYM, _daily(np.full(len(DAYS), 101.0)), provider="import")
    s.rebuild_manifest(SYM)
    return s


def _kit(st: MarketStore, tmp_path) -> T.Toolkit:
    return T.Toolkit(store=st, results=tmp_path / "plan_results", runner=Inline(st.root), db_path=tmp_path / "app.db", runs_dir=tmp_path / "results")


def test_a_plan_run_again_after_an_uncommitted_write_gets_a_new_id_and_the_first_record_stays(st, tmp_path):
    kit = _kit(st, tmp_path)
    plan = {"kind": "study", "symbol": SYM, "measure": {"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">", "right": "open"}}}
    r1 = kit.call("run_study", {"plan": plan, "question": "before"})
    c = np.full(len(DAYS), 101.0)
    c[-20:] = 99.0
    st.write_daily(SYM, _daily(c), provider="import")  # what a download in progress leaves: the data changed, no manifest yet
    r2 = kit.call("run_study", {"plan": plan, "question": "after"})
    assert r1["result_id"] != r2["result_id"]
    first = json.loads((tmp_path / "plan_results" / f"{r1['result_id']}.json").read_text())
    assert first["question"] == "before" and f"On {len(DAYS)} of {len(DAYS)} sessions" in first["headline"]
    assert f"On {len(DAYS) - 20} of {len(DAYS)} sessions" in r2["headline"]


def test_the_toolkit_fingerprint_changes_with_an_uncommitted_write(st, tmp_path):
    kit = _kit(st, tmp_path)
    before = kit._mark(SYM)
    st.write_daily(SYM, _daily(np.full(len(DAYS), 102.0)), provider="import")
    assert kit._mark(SYM) != before


def test_marking_a_session_partial_changes_the_dataset_version(st):
    key = st.datasets(SYM)[0]
    before = st.dataset_version(SYM)
    st.mark_sessions(key, {DAYS[5]: {"status": "partial"}})
    assert st.dataset_version(SYM) != before


def test_a_contract_list_and_a_derived_series_written_alone_change_the_dataset_version(tmp_path):
    s = MarketStore(tmp_path / "market")
    key = s.ensure_dataset("import", SYM, "options", "quote", "eod")
    s.write_contracts(key, pl.DataFrame({"occ": ["AUDC240315C00100000"], "expiration": [date(2024, 3, 15)], "strike": [100.0], "right": ["C"]}))
    v1 = s.dataset_version(SYM)
    s.write_contracts(key, pl.DataFrame({"occ": ["AUDC240315P00100000"], "expiration": [date(2024, 3, 15)], "strike": [100.0], "right": ["P"]}))
    v2 = s.dataset_version(SYM)
    assert v2 != v1
    s.write_iv_history(SYM, pl.DataFrame({"date": [DAYS[0]], "atm_iv_30d": [0.2], "atm_iv_front": [0.2], "close": [100.0]}), key)
    assert s.dataset_version(SYM) != v2


def test_a_recorded_split_changes_the_symbol_version(st):
    before = st.dataset_version(SYM)
    st.write_corporate_actions(SYM, pl.DataFrame({"ex_date": [DAYS[10]], "action": ["split"], "ratio": [2.0]}))
    assert st.dataset_version(SYM) != before


def test_a_symbol_without_corporate_actions_keeps_the_version_earlier_releases_gave(st):
    heads = {k.id: st.head(k)["version"] for k in st.datasets(SYM)}
    assert st.dataset_version(SYM) == MarketStore._combine(heads)


def test_a_same_size_rewrite_within_the_same_second_is_versioned(st):
    key = st.datasets(SYM)[0]
    p = st.dataset_dir(key) / "data" / "daily.parquet"
    base = 100.5 + np.arange(len(DAYS)) * 0.01  # distinct closes, so that one corrected value does not change the file's encoding
    st.write_daily(SYM, _daily(base), provider="import")
    st.rebuild_manifest(SYM)
    before = st.dataset_version(SYM)
    old = p.stat()
    # one corrected close; a value is chosen whose file has the committed file's size, as the audit saw it happen
    for fixed in np.round(base[7] + np.arange(1, 200) * 0.013, 3):
        c = base.copy()
        c[7] = fixed
        st.write_daily(SYM, _daily(c), provider="import")
        if p.stat().st_size == old.st_size:
            break
    else:
        pytest.fail("no corrected close kept the file's size")
    ns = old.st_mtime_ns + (1 if (old.st_mtime_ns + 1) // 10**9 == old.st_mtime_ns // 10**9 else -1)
    os.utime(p, ns=(ns, ns))
    assert int(p.stat().st_mtime) == int(old.st_mtime)
    assert st.dataset_version(SYM) != before
    assert pl.read_parquet(p).filter(pl.col("date") == DAYS[7])["close"][0] == pytest.approx(fixed)


def test_a_manifest_from_before_nanosecond_times_is_hashed_once_and_keeps_its_version(st):
    key = st.datasets(SYM)[0]
    base = st.dataset_dir(key)
    head = (base / "HEAD").read_text().strip()
    man = json.loads((base / "manifests" / head).read_text())
    for e in man["files"].values():
        e.pop("mtime_ns", None)  # what a manifest written by an earlier release looks like
    (base / "manifests" / head).write_text(json.dumps(man))
    before = st.dataset_version(SYM)
    (base / "DIRTY").touch()
    assert st.dataset_version(SYM) == before
    new = json.loads((base / "manifests" / (base / "HEAD").read_text().strip()).read_text())
    assert all("mtime_ns" in e for e in new["files"].values())
    restated = (base / "HEAD").read_text().strip()
    (base / "DIRTY").touch()
    assert st.dataset_version(SYM) == before
    assert (base / "HEAD").read_text().strip() == restated  # nothing changed since: no further manifest
