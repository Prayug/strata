"""Seed a throw-away data directory for the browser end-to-end tests.

    python -m tests.e2e_seed /path/to/empty/dir
    python -m tests.e2e_seed --v12 /path/to/that/dir      (e2e/zz_v12.spec.ts: adds the V12 saved results; see v12_results)

Writes the same small hand-built store the unit tests use (symbol TST, eight sessions of
one-minute bars with two 3% down days, and option trade prints for one of the qualifying
sessions), plus the V4 fixtures described in `seed`. It is a TEST FIXTURE with known answers, not market data: it is only ever
written to the directory given here, and the server that reads it runs with downloads off.
"""
from __future__ import annotations

import sys
from pathlib import Path


def seed(root: Path) -> None:
    root = root.expanduser().resolve()
    if any(p for p in root.rglob("*") if p.is_file()):
        raise SystemExit(f"{root} is not empty; refusing to write test fixtures into it")
    root.mkdir(parents=True, exist_ok=True)
    from strata.api import db
    from strata.api.settings import set_setting
    from strata.config import override_settings
    override_settings(data_dir=root)
    db.init_db()
    from tests.test_v3_agent import trade_store
    st = trade_store(root)
    set_setting("data.default_symbol", "TST")
    # The browser tests written before V10 are those of a user whose time zone is known and who has switched off the
    # go-ahead before a request with several parts (both are settings since V10). e2e/zz_v10.spec.ts switches the go-ahead
    # back on for the tests of it.
    set_setting("ui.timezone_confirmed", True)
    set_setting("ai.confirm_complex", False)
    # V4 fixtures: LNG has 1,500 daily sessions in which a fall of 2% or more is followed by a session that closes
    # about 1.2% above its open (so a hypothesis plan has something real to find), plus a second symbol and a
    # volatility index; and a small vendor-format archive for the bulk importer.
    from tests.test_v4_research import rich_store
    rich_store(root, sessions=1500, effect=1.2, intraday=0, sym="LNG")
    import zipfile
    from datetime import date, timedelta

    import polars as pl

    from strata.core import calendar as cal
    fx = root / "fixtures"
    fx.mkdir(exist_ok=True)
    rows = [{"underlying": "LNG", "optionroot": "x", "type": "call" if r == "C" else "put", "expiration": (d + timedelta(days=7)).strftime("%m/%d/%Y"), "quotedate": d.strftime("%m/%d/%Y"), "strike": float(k), "bid": 1.0, "ask": 1.2}
            for d in cal.trading_days(date(2024, 1, 2), date(2024, 1, 12)) for k in (95, 100, 105) for r in ("C", "P")]
    pl.DataFrame(rows).write_csv(fx / "quotes.csv")
    with zipfile.ZipFile(fx / "vendor_quotes.zip", "w", zipfile.ZIP_DEFLATED) as z:
        z.write(fx / "quotes.csv", "LNG_2024_01.csv")
    (fx / "quotes.csv").unlink()
    from strata.data.store import MarketStore
    st = MarketStore(root / "market")
    print(f"seeded {root}: symbols {sorted(st.stored_symbols())}")


V12_SYMBOL = "XYZ"
V12_FREE = {"commission_per_contract": 0, "slippage_percent": 0}


def v12_results(root: Path) -> None:
    """V12 (e2e/zz_v12.spec.ts): saved plan results for the library, the result pages and the comparison page. A symbol of its own,
    XYZ, with the hand-written prices of tests/test_v11_backtest.py (minute bars over two weeks of 2024 and same-day to eight-day
    option trade prints at six times of the day), so that no earlier fixture changes. Then the project's own command line
    (`python -m strata.plan --data-dir <this folder> run`) runs one study and one list of three backtests on it, which stores
    the results in <this folder>/plan_results exactly as a run from Claude Code would. Three backtests: a call every session,
    a call only after a session that rose (two sessions), a put every session; so leaving the second out of a comparison
    changes the sessions the other two share.

    Not part of `seed`: a symbol with option prints of its own adds a dataset that earlier browser tests count (the data page
    of e2e/lab.spec.ts), so the last spec, e2e/zz_v12.spec.ts, adds it to the running server's folder. Run twice, it does
    nothing the second time."""
    import json
    import subprocess
    from datetime import datetime, timezone

    import polars as pl

    from strata.data.providers import sources as SRC
    from strata.data.store import MarketStore, SymbolMeta
    from tests import test_v11_backtest as F
    from tests.helpers import et_epoch, write_minutes

    # only a folder this file seeded (its fixture archive is there), and only once
    if not (root / "fixtures" / "vendor_quotes.zip").is_file() or not (root / "market" / "LAYOUT").is_file():
        raise SystemExit(f"{root} is not a folder seeded by tests.e2e_seed; refusing to write test fixtures into it")
    done = root / "fixtures" / "v12" / "done"
    if done.is_file():
        return
    st = MarketStore(root / "market")
    st.upsert_symbol(SymbolMeta(symbol=V12_SYMBOL, kind="etf", multiplier=100.0))
    write_minutes(st, V12_SYMBOL, [F.PREV] + list(F.DAYS), F.spot)
    rows, index = [], []
    for d in F.DAYS:
        for exp in F.expirations(d):
            for k in F.STRIKES:
                for r in ("C", "P"):
                    occ = SRC.occ_symbol(V12_SYMBOL, exp, r, float(k))
                    for m in F.PRINTS:
                        px = F.option_price(d, m, k, r, exp)
                        ts = datetime.fromtimestamp(et_epoch(d, f"{(m - 1) // 60:02d}:{(m - 1) % 60:02d}"), tz=timezone.utc)
                        rows.append({"ts": ts, "occ": occ, "expiration": exp, "strike": float(k), "right": r,
                                     "open": px, "high": px, "low": px, "close": px, "volume": 10})
                    index.append({"date": d, "occ": occ, "expiration": exp, "strike": float(k), "right": r, "bars": len(F.PRINTS),
                                  "status": "ok", "pages": 1})
    st.write_option_bars(V12_SYMBOL, "testfeed", pl.DataFrame(rows).with_columns(pl.col("ts").cast(pl.Datetime("us", "UTC"))), index)

    call = {"id": "c", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 0}}
    put = {**call, "id": "p", "right": "put"}
    bt = {"kind": "backtest", "symbol": V12_SYMBOL, "entry": {"at": ["10:00"]}, "exits": {"time": "15:55"}, "costs": V12_FREE}
    study = {"kind": "study", "symbol": V12_SYMBOL, "where": [],
             "measure": [{"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">", "right": "open"}},
                         {"type": "frequency",
                          "outcome": {"type": "compare", "left": "close", "op": ">", "right": {"type": "price", "at": "10:00"}}}]}
    backtests = [{**bt, "legs": [call], "assumptions": ["one call every session"]},
                 {**bt, "legs": [call],
                  "entry": {"at": ["10:00"], "where": [{"type": "compare", "left": "prev_day_change_percent", "op": ">", "right": 0}]},
                  "assumptions": ["one call after a session that rose"]},
                 {**bt, "legs": [put], "assumptions": ["one put every session"]}]
    work = root / "fixtures" / "v12"
    work.mkdir(parents=True, exist_ok=True)
    (work / "study.json").write_text(json.dumps(study))
    (work / "backtests.json").write_text(json.dumps(backtests))
    backend = Path(__file__).resolve().parents[1]
    for name, q in (("study.json", "How often does XYZ close above its open?"),
                    ("backtests.json", "Calls every session, calls after a rise, or puts every session: which did better on XYZ?")):
        cmd = [sys.executable, "-m", "strata.plan", "--data-dir", str(root), "--json", "run", str(work / name), "--question", q]
        r = subprocess.run(cmd,
                           cwd=backend, capture_output=True, text=True, timeout=600)
        if r.returncode != 0:
            raise SystemExit(f"the v12 fixture plan {name} did not run ({r.returncode}): {(r.stderr or r.stdout)[-2000:]}")
    done.write_text("v12 results stored\n")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--v12":
        v12_results(Path(sys.argv[2]).expanduser().resolve())
        raise SystemExit(0)
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    seed(Path(sys.argv[1]))
