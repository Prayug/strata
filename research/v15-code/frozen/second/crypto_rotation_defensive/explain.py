"""Which cost arithmetic turns my rows into theirs? My files stay as they are; only `rebalance` is swapped in memory."""
import importlib.util, numpy as np
W = "@V15_WORK@"; ME = f"{W}/work/repl-P"
def load(name):
    sp = importlib.util.spec_from_file_location(name, f"{ME}/{name}.py"); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
def simple(units, cash, px, want, c):
    """cost on the dollars between wished and held shares of the account BEFORE the cost; then the wished shares of the rest"""
    have = units * px; total = have.sum() + cash; dollars = np.abs(want * total - have).sum(); left = total - c * dollars
    return want * left / px, (1 - want.sum()) * left, dollars / total, (total - left) / total
for k, name in (("B", "repl_crypto_rotation_defensive"), ("A", "repl_crypto_rotation")):
    m = load(name); q = np.load(f"{ME}/cmp_{k}.npz"); own = m.run(f"{W}/dev"); m.rebalance = simple; r = m.run(f"{W}/dev")
    dn, db = r["net"] - q["net2"], r["bench"] - q["bench2"]
    print(k, "with the simple cost: trades", int(r["traded"].sum()), "same days as mine", bool((r["traded"] == own["traded"]).all()), "| net largest |diff|", float(np.abs(dn).max()), "days > 1e-6:", int((np.abs(dn) > 1e-6).sum()), "| bench largest", float(np.abs(db).max()), "days > 1e-6:", int((np.abs(db) > 1e-6).sum()))
    j = np.argsort(-np.abs(dn))[:8]; print("   net left over on", [(str(r["dates"][x].astype("datetime64[D]")), round(float(dn[x]), 6), bool(r["traded"][x])) for x in j])
    j = np.argsort(-np.abs(db))[:8]; print("   bench left over on", [(str(r["dates"][x].astype("datetime64[D]")), round(float(db[x]), 6)) for x in j])
    print("   mean cost convention effect on net, bp a day", float((own["net"] - r["net"]).mean()), "| cost of my trades bp a day", float(sum(z["cost_bp"] for z in own["trades"]) / len(own["net"])))
