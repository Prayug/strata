"""The backtest page's 95% range and p-value (strata.plan.stats.mean_interval, a Student t interval) on a payoff shaped like
selling options: many small gains, a rare large loss. Synthetic, known answer: the true average trade is EXACTLY zero
(95% of trades make $40 to $60, 5% lose $950; one trade a session, closed the same day, so trades are independent).
A sound 5% two-sided test calls it significant 5% of the time, 2.5% on each side."""
import numpy as np

from strata.plan import insight, stats as PS

SIMS = 4000
example = None
for n in (40, 100, 250):
    rng = np.random.default_rng(n)
    pos = neg = none = 0
    for s in range(SIMS):
        loss = rng.random(n) < 0.05
        pnl = np.where(loss, -950.0, rng.uniform(40, 60, n))
        mi = PS.mean_interval(list(pnl))
        if mi["low"] > 0:
            pos += 1
            if example is None and n == 100:
                trades = [{"pnl": float(p), "entry_date": f"2024-01-{(i % 28) + 1:02d}", "commissions": 0.0, "slippage": 0.0} for i, p in enumerate(pnl)]
                rec = {"status": "confirmed", "kind": "backtest", "_trades": trades,
                       "figures": {"average_pnl_interval_95": [mi["low"], mi["high"]], "p_value": mi["p_value"], "t_stat": mi["t"]}}
                f = {x["id"]: x for x in insight.backtest(rec)["findings"]}
                example = (int(loss.sum()), f["sample"]["text"], f["chance"]["text"], f["chance"]["tone"])
        elif mi["high"] < 0:
            neg += 1
        none += not loss.any()
    print(f"{n:3d} trades: 95% range entirely ABOVE zero in {100 * pos / SIMS:5.1f}% of histories (sound: 2.5%), entirely below zero in {100 * neg / SIMS:4.1f}% (sound: 2.5%); "
          f"no losing trade at all in {100 * none / SIMS:4.1f}%")
print()
print(f"what the page says for one such history of 100 trades ({example[0]} losing trades happened to fall in it; 5 are expected):")
print("  ", example[1])
print("  ", example[2], f"[tone {example[3]}]")
