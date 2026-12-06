"""The exits of the withheld result of blake/bk-17#1 (tools-claude), counted from its stored record.

    python3 bk17_exits.py <docs/v11_evidence/heldout_run/tools-claude/results/f3d18c99b680.json>

Reads that one file and nothing else. (A run's stored plan results are kept on the developer's machine and are not in
the repository.) For every trade closed by the clock it compares the session of the
exit's signal (the session the plan closes it on) with the session it was closed on, and says whether the signal's
session is one of the seven the data provider holds only in part. It also lists the trades that were open across one
of those seven sessions. Times are New York time."""
import collections, datetime as dt, json, sys
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
PART = ("2024-01-22", "2024-01-23", "2024-01-24", "2024-01-29", "2024-02-02", "2024-02-26", "2024-03-15")  # docs/PLAN_BACKTEST.md


def when(ts):
    return dt.datetime.fromtimestamp(ts, NY)


def main(path):
    rec = json.load(open(path, encoding="utf-8"))
    trades = rec["_trades"]
    print(f"result {rec['result_id']}: status {rec['status']}; {len(trades)} trades; closed by: {dict(collections.Counter(t['exit_reason'] for t in trades))}")
    for c in rec["check"]["checks"]:
        if c.get("ok") is False or c.get("failed"):
            print(f"  failed check {c.get('name')}: checked {c.get('checked')}, failed {c.get('failed')}")
    n = collections.Counter()
    on_part = []
    for t in trades:
        if t["exit_reason"] != "custom_exit":
            continue
        if t.get("exit_signal_ts") is None:
            n["no signal time on record"] += 1
            continue
        sig, ex = when(t["exit_signal_ts"]), when(t["exit_ts"])
        if ex.date() == sig.date():
            n["closed on the signal's session, at the signal's minute" if ex == sig else "closed on the signal's session, at a later minute"] += 1
        elif sig.date().isoformat() in PART:
            n["closed on a later session; the signal's session is one held only in part"] += 1
            on_part.append(f"trade {t['id']} (signal {sig:%Y-%m-%d %H:%M}, closed {ex:%Y-%m-%d %H:%M})")
        else:
            n["closed on a later session; the signal's session is stored whole"] += 1
    print("exits by the clock:")
    for k, v in sorted(n.items()):
        print(f"  {v:4d}  {k}")
    print("  those whose signal fell on a session held only in part:", "; ".join(on_part) or "none")
    across = [t for t in trades if any(when(t["entry_ts"]).date().isoformat() < p <= when(t["exit_ts"]).date().isoformat() for p in PART)]
    print(f"trades open across one of the seven sessions held only in part: {len(across)} of {len(trades)}:")
    for t in across:
        sig = when(t["exit_signal_ts"]).strftime("%Y-%m-%d %H:%M") if t.get("exit_signal_ts") is not None else "none"
        print(f"  trade {t['id']}: entered {when(t['entry_ts']):%Y-%m-%d %H:%M}, closed {when(t['exit_ts']):%Y-%m-%d %H:%M} by {t['exit_reason']}, exit signal {sig}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
