"""perf2: break the fast path on purpose, one way at a time, in a throwaway copy of the tree, and run the differential test there.
Every mutation must make the test FAIL."""
import subprocess, sys, os, re
S = "<scratch>"
PY = "<repo>/backend/.venv/bin/python"
E, MK = "strata/engine/engine.py", "strata/engine/market.py"
MUT = {
 "M1 a quiet minute does not keep the position's best profit": (E, "p.peak_pnl = max(p.peak_pnl, p.trigger_pnl(q_exits[p.strategy_idx][2]))", "pass"),
 "M2 the minute of the clock exit itself is taken as quiet": (E, "(is_last or minute >= min(xq[0], cm))", "(is_last or minute > min(xq[0], cm))"),
 "M3 a quiet minute never works out the margin requirement": (E, "                    if not margin_same:\n                        self.margin_check(t)", "                    if False:\n                        self.margin_check(t)"),
 "M4 greeks left to be read later are dropped at the end of the session": (E, "            if later:\n                self._read_later(later)\n            for s in self.strategies:", "            later.clear()\n            for s in self.strategies:"),
 "M5 greeks left to be read later are dropped before a minute that is not quiet": (E, "                if later:\n                    self._read_later(later)\n                self.mark_all(t)", "                later.clear()\n                self.mark_all(t)"),
 "M6 an entry moment is taken as quiet": (E, "if s.pending or minute in times or", "if s.pending or"),
 "M7 the holding time is compared a minute late": (E, "(t - p.entry_ts) / 60 >= xq[1])", "(t - p.entry_ts) / 60 > xq[1])"),
 "M8 a bar is seen one tick late": (MK, 'seen_at = np.searchsorted(T, end, side="left")', 'seen_at = np.searchsorted(T, end, side="right")'),
 "M9 the underlying at a print is read one bar off": (MK, "    lo = max(lo - 1, 0)\n", "    lo = lo + 1\n"),
 "M10 contracts in a tick are not in key order (statistics by number, not by symbol)": (MK, "for j in sorted(range(C), key=occ_c.__getitem__)}", "for j in range(C)[::-1]}"),
 "M11 the account's highest equity is not kept in quiet minutes": (E, "                    eq = self.account.equity()\n                    self._peak_equity = max(self._peak_equity, eq)\n                    self.intraday_equity", "                    eq = self.account.equity()\n                    self.intraday_equity"),
 "M12 the last tick is taken as quiet for a clock exit": (E, "(is_last or minute >= min(xq[0], cm))", "(minute >= min(xq[0], cm))"),
}
only = sys.argv[1:]
for name, (f, old, new) in MUT.items():
    if only and not any(name.startswith(o + " ") for o in only):
        continue
    subprocess.run(["rsync", "-a", "--delete", "--exclude=__pycache__", "--exclude=.pytest_cache", f"{S}/perf2/{os.environ.get('TREE', 'tree2')}/", f"{S}/perf2/mut/"], check=True)
    src = open(f"{S}/perf2/mut/{f}").read()
    assert src.count(old) == 1, (name, src.count(old))
    open(f"{S}/perf2/mut/{f}", "w").write(src.replace(old, new))
    r = subprocess.run([PY, "-m", "pytest", "-p", "no:warnings", "-p", "no:cacheprovider", "-o", "addopts=", "-q", "tests/test_v13_perf2_identity.py"], cwd=f"{S}/perf2/mut",
                       env={**os.environ, "PYTHONPATH": f"{S}/perf2/mut", "PYTHONDONTWRITEBYTECODE": "1"}, capture_output=True, text=True)
    tail = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr[-200:]
    failed = sorted({re.sub(r"\[.*", "", l.split("::")[1].split(" ")[0]) for l in r.stdout.splitlines() if l.startswith("FAILED")})
    print(f"{'CAUGHT' if r.returncode != 0 else 'NOT CAUGHT'}  {name}: {tail}  {failed}", flush=True)
