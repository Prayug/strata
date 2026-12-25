"""Do votes of exactly zero occur, and do the two frozen files still give the saved figures?"""
import importlib.util, numpy as np
W = "@V15_WORK@"; ME = f"{W}/work/repl-P"
for k, name in (("B", "repl_crypto_rotation_defensive"), ("A", "repl_crypto_rotation")):
    sp = importlib.util.spec_from_file_location(name, f"{ME}/{name}.py"); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m)
    r = m.run(f"{W}/dev"); s = np.load(f"{ME}/own_{k}.npz"); print(k, "same as saved:", all(np.array_equal(r[x], s[x]) for x in ("dates", "net", "bench", "traded")), "trade days", int(r["traded"].sum()), len(r["trades"]))
    v = r["votes"] if k == "A" else 4 * r["s"]; print("   days with a vote of exactly zero:", int((np.abs(np.round(v)) % 2 == 1).sum()), "| two against two:", int((np.abs(v) < 1e-9).sum()), "| first day votes", float(v[0]))
