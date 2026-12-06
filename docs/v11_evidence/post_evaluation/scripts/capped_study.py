"""capped_study.py <out.json>

Runs one study of the older path that has more qualifying sessions than the 4,000 a stored result lists, the way the
application runs and stores it, and writes what the answer says of it: the reliability line, the verdict, and the answer to
"how much is explained by volatility?".

Run it from backend/ with STRATA_DATA_DIR set to a data folder that holds the market history. It reads the history and
writes nothing but <out.json>. The study is the one the reviewers of the changes used: SPY's daily sessions from 1990, on
which the previous session's return was above -3%, with a target of +0.3% and a stop of -0.3% from the open.
"""
import json
import sys

from strata.ai import answer as A
from strata.data.store import MarketStore
from strata.research import reasoning as RS
from strata.research import stats as ST
from strata.research.study import run_study

CFG = {"symbol": "SPY", "start": "1990-01-01", "end": "2026-11-27", "entry_time": "open",
       "condition": {"kind": "group", "op": "and", "children": [{"kind": "cond", "type": "expr", "params": {"expr": "previous_session.return_pct > -3"}}]},
       "target": {"kind": "pct", "value": 0.3}, "stop": {"kind": "pct", "value": -0.3}, "measure": "touch", "horizon": {"kind": "session"}}


def attempt(what):
    try:
        return what()
    except Exception as e:  # noqa: BLE001 - an older copy of the code may not have the function in this form
        return f"(not available on this code: {type(e).__name__}: {e})"


def main(dest: str) -> None:
    res = run_study(CFG)
    st = res["stats"]
    rob = attempt(lambda: ST.study_robustness(res, 1))
    vol = attempt(lambda: RS.volatility_explained(res, None, MarketStore()))
    out = {
        "study": CFG,
        "qualifying_sessions": st.get("qualifying_sessions"), "ambiguous": st.get("ambiguous"), "target_first": st.get("target_first"),
        "probability": st.get("probability"), "sessions_listed": len(res.get("sessions") or []),
        "keeps_every_qualifying_session": "all_qualifying_sessions" in res,
        "reliability_line": attempt(lambda: A.reliability(rob, 1, "r")),
        "verdict": rob.get("verdict") if isinstance(rob, dict) else rob,
        "volatility_answer": vol.get("answer") if isinstance(vol, dict) else vol,
        "volatility_facts": vol.get("facts") if isinstance(vol, dict) else None,
    }
    with open(dest, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1, default=str)
    for k in ("qualifying_sessions", "ambiguous", "target_first", "sessions_listed", "keeps_every_qualifying_session", "reliability_line", "verdict", "volatility_answer"):
        print(f"{k}: {out[k]}")


if __name__ == "__main__":
    main(sys.argv[1])
