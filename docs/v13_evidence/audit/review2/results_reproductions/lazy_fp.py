# Shows that the toolkit's code fingerprint names the code ON DISK at the moment it is first asked for, not the code the process
# loaded: a process that imported version A, then sees the files change to B before its first calculation, labels results "B".
# Runs on a scratch COPY of the frozen tree (cc/), never the repository.
import sys, subprocess, os
D = sys.argv[1]
sys.path.insert(0, D + "/backend")
import strata.plan.toolkit as T
import strata.plan.backtest as BT                      # calculation code loaded now (version A)
f = os.path.join(D, "backend/strata/plan/backtest.py")
orig = open(f).read()
try:
    open(f, "a").write("\nMARKER_B = 'edited after the process started'\n")   # the code on disk becomes B
    fp_seen = T.code_fingerprint()                        # first asked for now (as at a server's first plan run)
    print("loaded module has the B edit:", hasattr(BT, "MARKER_B"))
    fresh = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0,{D+'/backend'!r}); import strata.plan.toolkit as T; print(T.code_fingerprint())"],
                           capture_output=True, text=True).stdout.strip()
finally:
    open(f, "w").write(orig)
fresh_a = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0,{D+'/backend'!r}); import strata.plan.toolkit as T; print(T.code_fingerprint())"],
                         capture_output=True, text=True).stdout.strip()
print("fingerprint this process (running A) puts on its results:", fp_seen)
print("fingerprint of code B (a fresh process on B)           :", fresh)
print("fingerprint of code A (a fresh process on A)           :", fresh_a)
print("results computed by A are labelled B:", fp_seen == fresh and fp_seen != fresh_a)
