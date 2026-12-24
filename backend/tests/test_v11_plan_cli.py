"""V11: the manual way in. A plan written by hand or by any outside assistant is checked and run from the command line,
with the same refusals, the same verification and the same limits as every other way in."""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys

from tests import v11_fixture as F

PLANTED = "sk-planted-credential-that-must-never-leave"
ROOT = os.path.dirname(os.path.dirname(__file__))


def run(data_dir, *args: str, stdin: str | None = None, module: str = "strata.plan"):
    env = {**os.environ, "ANTHROPIC_API_KEY": PLANTED, "SOME_TOKEN": PLANTED, "STRATA_INSTANCE_GUARD": "0"}
    if data_dir:
        env.pop("STRATA_DATA_DIR", None)  # the option alone must decide the folder (without it, the suite's throw-away folder stays)
    cmd = [sys.executable, "-m", module, *(["--data-dir", str(data_dir)] if data_dir else []), *args]
    p = subprocess.run(cmd, input=stdin, capture_output=True, text=True, cwd=ROOT, env=env, timeout=180)
    assert PLANTED not in p.stdout and PLANTED not in p.stderr
    return p


def test_guide_schema_and_tools_need_no_data(tmp_path):
    g = run(None, "guide", "study")
    assert g.returncode == 0 and g.stdout.lstrip().startswith("HOW TO")
    s = run(None, "schema")
    assert s.returncode == 0 and "$defs" in json.loads(s.stdout)
    t = json.loads(run(None, "tools").stdout)
    assert [x["name"] for x in t["tools"]][:4] == ["describe_data", "plan_guide", "check_plan", "run_study"] and "Strata" in t["instructions"]
    assert not list(tmp_path.iterdir())


def test_a_plan_from_a_file_is_checked_run_verified_and_kept(tmp_path):
    F.build(tmp_path)
    before = {p.name for p in tmp_path.iterdir()}
    plan = tmp_path.parent / f"{tmp_path.name}_noon.json"
    plan.write_text(json.dumps(F.NOON))
    c = run(tmp_path, "check", str(plan))
    assert c.returncode == 0 and c.stdout.startswith("VALID.") and "12:01" in c.stdout
    r = run(tmp_path, "run", str(plan), "--question", "down at noon, green close?")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "CONFIRMED" in r.stdout and "7 of 14" in r.stdout and "verification: agreed" in r.stdout
    assert r.stdout.count("7 of 14") == 1  # the headline is printed once
    j = json.loads(run(tmp_path, "--json", "run", str(plan)).stdout)
    assert j["status"] == "confirmed" and j["figures"]["measure"]["k"] == 7 and j["figures"]["measure"]["n"] == 14
    shown = run(tmp_path, "show", j["result_id"])
    assert shown.returncode == 0 and "7 of 14" in shown.stdout
    # the only things written are its own results folder and (V14) the list of what is running
    assert {p.name for p in tmp_path.iterdir()} - before == {"plan_results", "work"}


def test_a_plan_on_standard_input_and_several_measures(tmp_path):
    F.build(tmp_path)
    plan = {**F.NOON, "more_measures": [{"type": "statistics", "value": {"type": "change", "from": "open", "to": "close"}}]}
    r = run(tmp_path, "run", "-", stdin=json.dumps(plan))
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.count("7 of 14") == 1 and r.stdout.count("figures (") == 2 and "averages" in r.stdout


def test_a_refused_plan_exits_1_with_the_reason_and_runs_nothing(tmp_path):
    F.build(tmp_path)
    bad = {**F.UP_DAY, "measure": {"type": "average", "value": "close"}}
    r = run(tmp_path, "run", "-", stdin=json.dumps(bad))
    assert r.returncode == 1 and r.stdout.startswith("NOT RUN (invalid_plan)") and "statistics" in r.stdout
    c = run(tmp_path, "check", "-", stdin=json.dumps({**F.UP_DAY, "symbol": "TSLA"}))
    assert c.returncode == 1 and "NOT VALID" in c.stdout and "not stored" in c.stdout
    n = run(tmp_path, "check", "-", stdin="this is not a plan")
    assert n.returncode == 1 and "NOT VALID" in n.stdout
    missing = run(tmp_path, "run", str(tmp_path / "no_such_plan.json"))
    assert missing.returncode == 1 and "cannot read the plan" in missing.stderr
    gone = run(tmp_path, "show", "../../etc/passwd")
    assert gone.returncode == 1 and "NOT RUN (not_found)" in gone.stdout
    assert not (tmp_path / "plan_results").exists() or not list((tmp_path / "plan_results").iterdir())


def test_a_folder_that_is_not_a_strata_data_folder_is_refused_and_left_alone(tmp_path):
    r = run(tmp_path, "check", "-", stdin=json.dumps(F.UP_DAY))
    assert r.returncode != 0 and "not a Strata data folder" in (r.stdout + r.stderr)
    assert not list(tmp_path.iterdir())


def test_the_strata_command_reaches_both_without_taking_the_instance_lease(tmp_path):
    F.build(tmp_path)
    r = run(None, "plan", "--data-dir", str(tmp_path), "check", "-", stdin=json.dumps(F.NOON), module="strata.cli")
    assert r.returncode == 0 and r.stdout.startswith("VALID.")
    m = run(None, "mcp", "--data-dir", str(tmp_path), "--self-test", module="strata.cli")
    if importlib.util.find_spec("mcp") is None:  # the optional package is not installed: the command says so and stops
        # V13 (macos-app-5): the advice names the install that works (uv into backend/.venv, extras mcp and ml), not `strata[mcp]`
        assert m.returncode == 3 and "uv pip install" in m.stderr and "[mcp,ml]" in m.stderr
    else:
        assert m.returncode == 0 and json.loads(m.stdout.strip().splitlines()[-1])["ok"] is True
    assert not [p.name for p in tmp_path.iterdir() if "lease" in p.name or "lock" in p.name]
