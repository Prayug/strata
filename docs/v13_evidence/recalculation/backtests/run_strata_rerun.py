#!/usr/bin/env python
"""Run the six plans through Strata's toolkit on the SANDBOX store and fetch every trade (get_trades)."""
import json, os, sys, time
OUT = "<scratch>/findings/recompute-backtests"
data = "<scratch>/sandbox/recompute-backtests"


def main():
    assert os.path.realpath(data) != os.path.realpath("<repo>/data")
    os.environ.update(STRATA_DATA_DIR=data, STRATA_NO_DOTENV="1", STRATA_OFFLINE="1", STRATA_SECRET_STORE="file", STRATA_INSTANCE_GUARD="0")
    os.environ.setdefault("POLARS_MAX_THREADS", "2")
    sys.path.insert(0, "<repo>/backend")
    from strata import mcp_server as M
    a = M._parse(["--data-dir", data, "--workers", "1"])
    tk, pool = M.build_toolkit(a)
    plans = json.load(open(f"{OUT}/plans.json"))
    which = sys.argv[1:] or sorted(plans)
    try:
        for n in which:
            t0 = time.time()
            r = tk.call("run_backtest", {"plan": plans[n]})
            json.dump(r, open(f"{OUT}/rerun/strata_{n}_result.json", "w"), indent=1, default=str)
            rid = r.get("result_id")
            print(n, "status", r.get("status"), "rid", rid, "secs", round(time.time() - t0, 1), flush=True)
            print("   headline:", r.get("headline"), flush=True)
            if not rid:
                print("   ERROR:", json.dumps(r, default=str)[:1500]); continue
            rows, off = [], 0
            while True:
                g = tk.call("get_trades", {"result_id": rid, "which": "all", "sort": "date", "offset": off, "limit": 500})
                body = g.get("unconfirmed") if g.get("status") == "withheld" and isinstance(g.get("unconfirmed"), dict) else g
                tr = body.get("trades") or []
                if off == 0:
                    json.dump({k: v for k, v in body.items() if k != "trades"}, open(f"{OUT}/rerun/strata_{n}_trades_meta.json", "w"), indent=1, default=str)
                rows += tr
                off += len(tr)
                if not tr or off >= (body.get("total") or 0):
                    break
            json.dump(rows, open(f"{OUT}/rerun/strata_{n}_trades.json", "w"), default=str)
            print("   trades fetched:", len(rows), "total said:", body.get("total"), flush=True)
    finally:
        try: pool.close()
        except Exception: pass


if __name__ == "__main__":
    main()
