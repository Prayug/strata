"""What this family put into the register: rows, distinct configurations, refusals; and the last stored figure of every registered spec."""
import v15kit as K, collections
R = [r for r in K.rows() if r["family"] == "band_gap_aligned"]; print("rows", len(R), "by kind", dict(collections.Counter(r["kind"] for r in R)), "status", dict(collections.Counter(r["status"] for r in R)), "distinct specs", len({r["spec_hash"] for r in R}), "of them tables", len({r["spec_hash"] for r in R if "table" in r["spec"]}))
print("distinct trade rules run", len({r["spec_hash"] for r in R if "table" not in r["spec"]}), "| on 2011-2015", len({r["spec_hash"] for r in R if "table" not in r["spec"] and r["spec"].get("window", [""])[0][:4] == "2011"}), "| on 2016-2021", len({r["spec_hash"] for r in R if "table" not in r["spec"] and r["spec"].get("window", [""])[0][:4] == "2016"}))
for r in R:
    if r["kind"] != "diagnostic": m = r["metrics"]; print(r["seq"], r["time"], r["kind"], r["spec"]["gap_unit"], r["spec"]["gap_min"], r["spec"]["keep"], m["trades"], m["per_day_traded"], m["excess"], m["net"]["p"], m["exc"]["p"], m["controls"]["p_days"], m["top"]["top5pct"], r["id"])
