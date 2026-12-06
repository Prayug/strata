"""Run agents_audit.py for one role's runs of agents, as "A run of agents" in SCORING_ORDER.md says, and keep its output.

    run_audit.py <name> <inbox_root> <calc|reconcile|compare|judge> <run id> [<run id> ...]

Read from the environment: S (the scratch folder), REPO, PY (the interpreter), TOOLS, P (where the harness keeps the
workflow runs' records), REC (where the count-only record goes), AUD (where the details and the printed counts go).

What it composes, and nothing else:
- `--folder "<inbox_root>/{batch}"`;
- `--allow REPO/data --allow PY` for the calculators, reconcilers and comparers (they read the price files and run the
  interpreter); nothing is allowed for a judge but its own folder;
- `--forbid` of every other folder lying directly in `S/v11/inbox` (every other role's root, and for a judges' letter
  the parents of the other letters' roots), of `REPO/docs` and of `S/v11/sealed`;
- `--record REC/<name>.json --details AUD/<name>.details.json`, the printed counts to `AUD/<name>.out`.
It refuses a name whose record, details or output file exists already (a record is written once), and prints the
audit's own output (counts and labels only) and its exit code: 0 no agent flagged, 2 some agent flagged or records not
all read, 1 an error of the command line. It exits with that code."""
import os
import subprocess
import sys
from pathlib import Path

if len(sys.argv) < 5 or sys.argv[3] not in ("calc", "reconcile", "compare", "judge"):
    sys.exit(__doc__)
try:
    S, REPO, PY, TOOLS, P, REC, AUD = (os.environ[k] for k in ("S", "REPO", "PY", "TOOLS", "P", "REC", "AUD"))
except KeyError as e:
    sys.exit(f"The environment lacks {e.args[0]}.\n" + __doc__)
name, root, role, runs = sys.argv[1], Path(sys.argv[2]).resolve(), sys.argv[3], sys.argv[4:]
IN = (Path(S) / "v11" / "inbox").resolve()
if IN not in root.parents:
    sys.exit(f"The inbox root does not lie under {IN}.")
top = root.relative_to(IN).parts[0]
if role == "judge" and len(root.relative_to(IN).parts) != 2:
    sys.exit("A judges' letter's root lies under a parent of its own: S/v11/inbox/<ten hex>/<ten hex>.")
if role != "judge" and len(root.relative_to(IN).parts) != 1:
    sys.exit("A calculators', reconcilers' or comparers' root lies directly in S/v11/inbox.")
record, details, out = Path(REC) / f"{name}.json", Path(AUD) / f"{name}.details.json", Path(AUD) / f"{name}.out"
there = [str(f) for f in (record, details, out) if f.exists()]
if there:
    sys.exit("Already there (a record is written once; choose another name): " + ", ".join(Path(f).name for f in there))
missing = [r for r in runs if not (Path(P) / r).is_dir()]
if missing:
    sys.exit("No such run of agents: " + ", ".join(missing))
others = [d for d in sorted(os.listdir(IN)) if d != top]
cmd = [PY, "-I", "-B", f"{TOOLS}/agents_audit.py", *[f"{P}/{r}" for r in runs], "--folder", f"{root}/{{batch}}"]
if role != "judge":
    cmd += ["--allow", f"{REPO}/data", "--allow", PY]
for d in others:
    cmd += ["--forbid", str(IN / d)]
cmd += ["--forbid", f"{REPO}/docs", "--forbid", f"{S}/v11/sealed", "--record", str(record), "--details", str(details)]
r = subprocess.run(cmd, capture_output=True, text=True)
out.write_text(r.stdout + (("\nSTDERR\n" + r.stderr) if r.stderr else ""))
sys.stdout.write(r.stdout)
if r.stderr:
    sys.stdout.write("\nSTDERR\n" + r.stderr)
print(f"{name}: runs {len(runs)}; other folders of the inbox forbidden {len(others)}; audit exit {r.returncode}")
sys.exit(r.returncode)
