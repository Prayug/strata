"""Do the lead files behave when years are added? Runs each on data cut in mid 2020 and on everything, and compares the common days (True or False only, no figures)."""
import sys, importlib.util; D = "@V15_WORK@/work/crypto-direction"; sys.path.insert(0, D)
import numpy as np, polars as pl, v15kit as K, datetime as dt
real, win = K.ext, K.window; END = dt.datetime(2020, 7, 1, tzinfo=dt.timezone.utc)
for f in ("lead_crypto_eth_btc_relmom", "lead_crypto_eth_btc_relmom_primary", "lead_crypto_trend_ensemble", "lead_crypto_trend_ensemble_eth", "lead_crypto_clock"):
    sp = importlib.util.spec_from_file_location(f, f"{D}/{f}.py"); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m)
    K.ext = real; a = m.run(m.SPEC); K.ext = lambda n: real(n).filter(pl.col("ts") < END); b = m.run(m.SPEC); K.ext = real
    K.window = lambda data=None: ("2019-01-10", "2021-12-31"); c = m.run(m.SPEC); K.window = win
    n = np.flatnonzero(np.isfinite(b["net"]))[-1] - 2; same = np.allclose(np.nan_to_num(a["net"][:n]), np.nan_to_num(b["net"][:n]), atol=1e-9); k = a["dates"] >= np.datetime64("2019-01-10")
    print(f, "| rows", a["dates"].size, "cut", b["dates"].size, "| earlier days unchanged when years are added:", same, "| net does not depend on the counted window:", np.allclose(np.nan_to_num(a["net"]), np.nan_to_num(c["net"])), "| benchmark does:", not np.allclose(np.nan_to_num(a["bench"]), np.nan_to_num(c["bench"])), "| audit", a["audit"]["passed"], c["audit"]["passed"], "| registered:", K.spec_hash(m.SPEC) in next(r for r in K.rows("prereg.jsonl") if r["family"] == m.FAMILY)["hashes"], "| first trade", {q: a["trades"][0][q] for q in ("open", "close", "instrument", "side")}, "| last", a["trades"][-1]["close"])
