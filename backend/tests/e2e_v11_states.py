"""For the browser test e2e/zz_v11_states.spec.ts only: turn a stored result of the browser tests' throw-away data directory
into a withheld one, by running its plan again through the toolkit with one check made to fail.

    python -m tests.e2e_v11_states <e2e data dir> '<plan JSON>'

The plan is the one the browser test has just run in a notebook, so its result id is already stored there (and known to that
notebook). It is run again here with `strata.plan.toolkit.Toolkit` on the same store, so the id is the same, and the record
that `ResultStore.save` writes replaces it. Nothing is written by hand: one input of a check is changed, and the application's
own code then sets what a failed check sets.
  - a study: the second, independent calculation leaves out the last of the sessions it selected, so the two calculations
    do not agree (strata.plan.result._run_one);
  - a backtest: the audit's summary reports a net result one dollar higher than the record's, so the check "the audit's
    figures equal the record's" fails (strata.plan.backtest.run).
Prints one JSON line: the result id, whether a result with that id was stored before, the new record's status and headline, and
`hidden`, read back from the stored record: the values a withheld answer must not show (a backtest: the record's unconfirmed
net_pnl; a study: the two calculations' values at their first difference).
It refuses any directory that is not a seeded throw-away one, so the user's own data is never touched.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def withhold(root: Path, plan: dict) -> dict:
    root = root.expanduser().resolve()
    real = (Path(__file__).resolve().parents[2] / "data").resolve()
    if root == real or real in root.parents or not (root / "scripted_llm.json").is_file():
        raise SystemExit(f"{root} is not the throw-away data directory of the browser tests; refusing to write to it")
    from strata.config import override_settings
    override_settings(data_dir=root)
    from strata.data.store import MarketStore
    from strata.plan import backtest, result
    from strata.plan.toolkit import Toolkit
    from strata.plan.worker import Inline

    first, second = result._calculators()

    def second_leaving_one_out(p, store):
        out = dict(second(p, store))
        out["selected"] = list(out.get("selected") or [])[:-1]
        return out

    real_auditor = backtest._default_auditor()

    def auditor_one_dollar_off(*a, **kw):
        out = dict(real_auditor(*a, **kw))
        summ = dict(out.get("summary") or {})
        summ["net_pnl"] = float(summ.get("net_pnl") or 0.0) + 1.0
        out["summary"] = summ
        return out

    result._calculators = lambda: (first, second_leaving_one_out)
    backtest._default_auditor = lambda: auditor_one_dollar_off
    store = MarketStore()
    kit = Toolkit(store=store, runner=Inline(store.root))
    node = kit.parse(plan)
    rid = result.plan_id(node, kit._mark(node.symbol))
    existed = (kit.results.root / f"{rid}.json").is_file()
    r = kit.call("run_backtest" if plan.get("kind") == "backtest" else "run_study", {"plan": plan})
    if r.get("error"):
        raise SystemExit(f"the plan did not run: {r['error']}")
    # the values the withheld record holds but must not show, read back from the stored record itself
    rec = json.loads((kit.results.root / f"{r['result_id']}.json").read_text())
    if rec.get("kind") == "backtest":
        hidden = {"net_pnl": (rec.get("unconfirmed_figures") or {}).get("net_pnl")}
    else:
        d = ((rec.get("check") or {}).get("differences") or [{}])[0]
        hidden = {"first": d.get("first"), "second": d.get("second")}
    return {"result_id": r["result_id"], "existed": existed, "status": r.get("status"), "headline": r.get("headline"), "hidden": hidden}


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    os.environ.setdefault("STRATA_OFFLINE", "1")
    print(json.dumps(withhold(Path(sys.argv[1]), json.loads(sys.argv[2]))))
