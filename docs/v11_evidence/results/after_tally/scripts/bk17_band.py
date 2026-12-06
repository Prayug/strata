"""The late exits of the withheld result of blake/bk-17#1 (tools-claude) against the index of stored option trades.

    python bk17_band.py <docs/v11_evidence/heldout_run/tools-claude/results/f3d18c99b680.json> <the market folder, data/market>
    (run with the application's Python, which has polars)

Reads the stored result and, in the market folder, the index of stored IWM option trades and the list of its sessions;
writes nothing. Neither the stored result nor the market folder is in the repository.

For every trade closed by the clock on a later session than the one its exit was decided on: on the session of the
decision, has each option leg a row in the index (one row for each contract fetched on a session), and does the strike
of a leg without one lie inside the lowest and highest strike stored that session for the leg's expiration and right?
For the trades decided on a session the store does not hold whole it also lists every session on which each leg's
contract has a row. Times are New York time."""
import collections, datetime as dt, json, sys
from zoneinfo import ZoneInfo

import polars as pl

NY = ZoneInfo("America/New_York")
BASE = "/datasets/alpaca/IWM/options/trade/1m/v1/"


def not_whole(sessions):
    """The dates the store's own list of sessions gives a status other than ok."""
    out = set()

    def walk(x, key=None):
        if isinstance(x, dict):
            if key and x.get("status") not in (None, "ok", "complete"):
                out.add(key)
            for k, v in x.items():
                walk(v, k)
        elif isinstance(x, list):
            for v in x:
                if isinstance(v, dict) and v.get("date") and v.get("status") not in (None, "ok", "complete"):
                    out.add(str(v["date"]))
                walk(v)
    walk(sessions)
    return out


def main(record, market):
    d = json.load(open(record))
    idx = pl.read_parquet(market + BASE + "index.parquet").with_columns(
        pl.col("date").cast(pl.Utf8).alias("_d"), pl.col("expiration").cast(pl.Utf8).alias("_e"),
        pl.col("right").cast(pl.Utf8).str.slice(0, 1).str.to_uppercase().alias("_r"))
    part = not_whole(json.load(open(market + BASE + "sessions.json")))
    print("sessions the store does not hold whole: " + ", ".join(sorted(part)))
    kinds, shown = collections.Counter(), []
    for t in d["_trades"]:
        if t["exit_reason"] != "custom_exit" or t.get("exit_signal_ts") is None:
            continue
        decided = dt.datetime.fromtimestamp(t["exit_signal_ts"], NY)
        closed = dt.datetime.fromisoformat(t["exit_time"]).astimezone(NY)
        if closed.date() <= decided.date():
            continue
        day = decided.date().isoformat()
        legs = []
        for leg in t["legs"]:
            if leg.get("kind") != "option":
                continue
            rows = idx.filter((pl.col("_d") == day) & (pl.col("_e") == str(leg["expiration"])) & (pl.col("_r") == leg["right"]))
            own = rows.filter(pl.col("strike") == float(leg["strike"])).height
            lo, hi = (rows["strike"].min(), rows["strike"].max()) if rows.height else (None, None)
            every = idx.filter((pl.col("_e") == str(leg["expiration"])) & (pl.col("_r") == leg["right"]) & (pl.col("strike") == float(leg["strike"])))
            legs.append({"leg": "%s%g expiring %s" % (leg["right"], leg["strike"], leg["expiration"]), "rows": own,
                         "stored": "%g to %g" % (lo, hi) if rows.height else "none", "inside": bool(rows.height) and lo <= float(leg["strike"]) <= hi,
                         "sessions": ", ".join(sorted(set(every["_d"].to_list()))) or "none"})
        without = [x for x in legs if not x["rows"]]
        kinds[("the decision's session is one the store does not hold whole" if day in part else "the decision's session is stored whole",
               "%d of its %d legs without a row" % (len(without), len(legs)),
               "none" if not without else ("each such leg's strike outside the strikes stored" if all(not x["inside"] for x in without) else "a such leg's strike inside the strikes stored"))] += 1
        if day in part:
            shown.append("  trade %s: decided %s, closed %s; " % (t["id"], decided.strftime("%Y-%m-%d %H:%M"), closed.strftime("%Y-%m-%d %H:%M"))
                         + "; ".join("%s: %s that session (strikes stored that session for its expiration and right: %s; sessions on which this contract has a row: %s)"
                                     % (x["leg"], "a row" if x["rows"] else "no row", x["stored"], x["sessions"]) for x in legs))
    print("trades closed by the clock on a later session than the one the exit was decided on: %d" % sum(kinds.values()))
    for k, n in sorted(kinds.items()):
        print("  %4d  %s; %s; %s" % ((n,) + k))
    print("those decided on a session the store does not hold whole:")
    print("\n".join(shown))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
