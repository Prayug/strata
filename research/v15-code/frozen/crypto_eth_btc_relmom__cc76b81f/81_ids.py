import json, v15kit as K
want = ("e9f1b835", "93486f92", "cb8710d3", "36ef4b42", "4a36488e", "b00b79d8", "b2d40723", "b8669bb1", "0944bbd2")
for r in K.rows():
    if r["team"] == "crypto-direction" and r["id"][-8:] in want: m = r["metrics"]; print(r["id"], r["family"], r["kind"], "| net", m["per_day"], m["net"]["p"], "| exc", m["excess"], m["exc"]["p"], "| x2", m["x2"], "x4", m["x4"], "| bets", m["bets"], "days", m["days"])
for f in ("crypto_trend_ensemble", "crypto_clock", "crypto_weekend_fade", "crypto_eth_btc_relmom"):
    t = K.family_table(f, use="excess"); n = K.family_table(f, use="net"); print(f, "family p on excess: primary", [z["family_p"] for z in t if z["kind"] == "primary"], "best", t[0]["family_p"], json.dumps(t[0]["spec"])[:160], "| on net: primary", [z["family_p"] for z in n if z["kind"] == "primary"], "best", n[0]["family_p"])
    if f in ("crypto_trend_ensemble", "crypto_clock"): print("    others on excess:", [(z["spec"].get("coin"), z["spec"].get("hold", ""), z["family_p"]) for z in t])
