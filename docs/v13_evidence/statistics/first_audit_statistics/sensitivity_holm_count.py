"""strata.research.sensitivity.underlying_map on the sandbox copy of the real market store (read-only): the note says
significance "is corrected for all" the cells evaluated (Holm). How many hypotheses does the correction actually count?"""
from strata.data.store import MarketStore
from strata.research import robust as R
from strata.research import sensitivity as SN

store = MarketStore()
for name in ("volatility_vs_condition", "decline_vs_horizon", "streak_vs_horizon"):
    out = SN.underlying_map("SPY", SN.PRESETS[name], store=store)
    ok = [c for c in out["cells"] if c["status"] == "ok"]
    with_p = [c for c in ok if c.get("p_value") is not None]
    sig = [c for c in ok if c["significant"]]
    all_m = R.adjust([c.get("p_value") for c in ok], "holm", m=len(out["cells"]))
    sig_all = [c for c, a in zip(ok, all_m) if a is not None and a < 0.05 and not c["thin"]]
    print(f"{name}: {len(out['cells'])} cells evaluated; cells with a p-value (what Holm counted): {len(with_p)}; "
          f"'significant' observed {len(sig)}; with the correction counting all {len(out['cells'])} cells: {len(sig_all)}")
    print("   note:", out["notes"][0])
    lost = [(c["x"], c["y"], round(c["p_value"], 5), round(c["p_adjusted"], 4), round(a, 4)) for c, a in zip(ok, all_m) if c["significant"] and not (a is not None and a < 0.05)]
    if lost:
        print("   cells called significant that are not once every cell is counted (x, y, p, adjusted as shown, adjusted over all):", lost)
print("the call itself: R.adjust([0.012, None, None, None], 'holm') ->", R.adjust([0.012, None, None, None], "holm"), "; counting the 4 cells ->", R.adjust([0.012, None, None, None], "holm", m=4))
