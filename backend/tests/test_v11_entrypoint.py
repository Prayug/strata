"""V11, after the evaluation: the container's start-up script (scripts/docker-entrypoint.sh).

For the research tools for an AI assistant the script must do nothing at all: no preparation, no download and nothing on
standard output before the program's own first line, because one line there breaks the MCP client's connection. For every
other command it prepares the database first (`strata init --fetch`, or `strata init` with STRATA_SKIP_FETCH=1); its own
messages and whatever the preparation prints go to standard error, so the script itself never writes to standard output.

The script is run under sh (and dash and bash where they are installed) with stand-in programs named `strata`, `python`
(python3, python3.12) and `node` first on PATH. Each stand-in prints one line, "RAN <name> [arg] [arg] ...", so what reached standard output is seen exactly,
and adds its name and first argument to the file ORDER_LOG names, so the order in which the programs ran is seen too.
`strata init` exits with INIT_RC. Nothing real is started, prepared or downloaded, and no container is used: the script is
exercised with stand-in programs only.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "docker-entrypoint.sh"
SHELLS = [s for s in ("sh", "dash", "bash") if shutil.which(s)]
pytestmark = pytest.mark.skipif(not shutil.which("sh"), reason="no sh on this machine")

STAND_IN = """#!/bin/sh
printf 'RAN %s' "${0##*/}"; printf ' [%s]' "$@"; printf '\\n'
if [ -n "${ORDER_LOG:-}" ]; then printf '%s %s\\n' "${0##*/}" "${1-}" >> "$ORDER_LOG"; fi
if [ "$1" = "init" ]; then exit "${INIT_RC:-0}"; fi
exit "${PROG_RC:-0}"
"""


@pytest.fixture
def bin_dir(tmp_path):
    d = tmp_path / "bin"
    d.mkdir()
    for name in ("strata", "python", "python3", "python3.12", "node"):
        (d / name).write_text(STAND_IN)
        (d / name).chmod(0o755)
    return d


def run(shell: str, bin_dir: Path, *args: str, **env: str) -> subprocess.CompletedProcess:
    log = bin_dir.parent / "order.log"
    log.write_text("")
    e = {"PATH": f"{bin_dir}{os.pathsep}/usr/bin{os.pathsep}/bin", "ORDER_LOG": str(log), **env}
    r = subprocess.run([shell, str(SCRIPT), *args], capture_output=True, text=True, env=e, timeout=30)
    r.order = log.read_text().splitlines()  # the stand-in programs that ran, in order: "<name> <first argument>"
    return r


def ran(name: str, *args: str) -> str:
    return f"RAN {name}" + "".join(f" [{a}]" for a in args) + "\n"


def test_the_script_is_valid_for_each_shell():
    assert SCRIPT.is_file()
    for shell in SHELLS:
        r = subprocess.run([shell, "-n", str(SCRIPT)], capture_output=True, text=True, timeout=30)
        assert r.returncode == 0, (shell, r.stderr)


# ----------------------------------------------------------------------------- the research tools: nothing before the program
TOOL_FORMS = [
    ("strata", "mcp"),
    ("strata", "mcp", "--results-dir", "/a b/c"),
    ("strata", "plan", "run", "my plan.json"),
    ("{bin}/strata", "mcp"),
    ("python", "-m", "strata.mcp_server"),
    ("python", "-m", "strata.mcp_server", "--self-test"),
    ("python", "-B", "-m", "strata.plan", "run", "x.json"),
    ("python", "-mstrata.mcp_server"),
    ("python", "-mstrata.plan", "check", "x.json"),
    ("python3", "-u", "-X", "utf8", "-m", "strata.mcp_server"),
    ("{bin}/python3.12", "-m", "strata.mcp_server"),
    ("python", "-m", "strata.cli", "mcp"),
    ("python", "-m", "strata.cli", "plan", "run", "x.json"),
    # V11, after the evaluation: -W takes the next word as its value; short options written together, as Python reads them (in
    # a group the first of c, m, W, X decides); the one long option that takes a value
    ("python", "-W", "ignore", "-m", "strata.mcp_server"),
    ("python", "-Bm", "strata.plan", "run", "x.json"),
    ("python", "-um", "strata.mcp_server"),
    ("python", "-Bmstrata.plan", "check", "x.json"),
    ("python", "-BW", "ignore", "-m", "strata.plan"),
    ("python", "-BXutf8", "-m", "strata.mcp_server"),
    ("python", "-BX", "utf8", "-um", "strata.mcp_server"),
    ("python", "--check-hash-based-pycs", "never", "-m", "strata.mcp_server"),
]


@pytest.mark.parametrize("shell", SHELLS)
@pytest.mark.parametrize("form", TOOL_FORMS, ids=lambda f: " ".join(f))
def test_a_research_tool_gets_nothing_before_its_own_line(shell, bin_dir, form):
    args = [a.replace("{bin}", str(bin_dir)) for a in form]
    r = run(shell, bin_dir, *args, INIT_RC="1", PROG_RC="5")
    # the program's own line is the very first thing on standard output, with its arguments intact; nothing was prepared
    assert r.stdout == ran(Path(args[0]).name, *args[1:]), r.stdout
    assert r.stderr == "" and r.returncode == 5  # exec: the program's exit code is the container's
    assert len(r.order) == 1 and not r.order[0].startswith("strata init")


# ----------------------------------------------------------------------------- every other command is prepared first
OTHER_FORMS = [
    ("strata", "serve", "--host", "0.0.0.0"),
    ("strata", "serve", "--title", "x -m strata.plan y"),  # an argument that merely holds the words does not count
    ("strata", "fetch", "-m", "strata.plan"),
    ("python", "app.py", "-m", "strata.mcp_server"),       # a script, not the module
    ("python", "-c", "print(1)", "-m", "strata.plan"),
    ("python", "-m", "strata.cli", "serve"),
    ("python", "-m", "strata.plans"),
    ("strata", "mcpx"),
    ("sh", "-c", "strata mcp"),                           # a command run through a shell is not looked into (docs/MCP.md)
    # V11, after the evaluation: what Python itself does not read as a module to run
    ("python", "--", "-m", "strata.plan"),                # after --, -m is the name of a script
    ("python", "-cimport sys", "-m", "strata.plan"),      # code joined to -c; -m is an argument of the code
    ("node", "-m", "strata.plan"),                        # not Python
    ("python", "-Bc", "m", "-m", "strata.plan"),          # c comes first in the group: the code is "m"
    ("python", "-Bc", "-m", "strata.plan"),               # the code is "-m"; strata.plan is an argument of it
    ("python", "-Wm", "strata.plan"),                     # "m" is W's value; strata.plan is then a script
    ("python", "--check-hash-based-pycs", "-m", "strata.plan"),  # -m is the long option's value; strata.plan is a script
    ("python", "-Bm"),                                    # -m with no module
]


@pytest.mark.parametrize("shell", SHELLS)
@pytest.mark.parametrize("form", OTHER_FORMS, ids=lambda f: " ".join(f))
def test_another_command_is_prepared_first(shell, bin_dir, form):
    r = run(shell, bin_dir, *form)
    # the preparation ran first, and what it printed went to standard error: only the program's own line is on standard output
    assert r.order[0] == "strata init" and len(r.order) == 2, r.order
    assert r.stderr == ran("strata", "init", "--fetch") and r.returncode == 0
    assert r.stdout == (ran("strata", "mcp") if form[0] == "sh" else ran(form[0], *form[1:])), r.stdout


@pytest.mark.parametrize("shell", SHELLS)
def test_strata_serve_is_prepared_and_skip_fetch_prepares_without_downloading(shell, bin_dir):
    r = run(shell, bin_dir, "strata", "serve")
    assert (r.stderr, r.stdout, r.returncode) == (ran("strata", "init", "--fetch"), ran("strata", "serve"), 0)
    assert r.order == ["strata init", "strata serve"]
    r = run(shell, bin_dir, "strata", "serve", STRATA_SKIP_FETCH="1")
    assert (r.stderr, r.stdout, r.returncode) == (ran("strata", "init"), ran("strata", "serve"), 0)
    assert r.order == ["strata init", "strata serve"]


# ----------------------------------------------------------------------------- a failed preparation: messages and exit codes
@pytest.mark.parametrize("shell", SHELLS)
def test_a_failed_download_is_said_on_standard_error_and_the_server_still_starts(shell, bin_dir):
    r = run(shell, bin_dir, "strata", "serve", INIT_RC="1", PROG_RC="0")
    assert r.stdout == ran("strata", "serve")
    assert r.stderr == ran("strata", "init", "--fetch") + "[strata] market data download failed; use Data > Get more in the app\n"
    assert r.returncode == 0 and r.order == ["strata init", "strata serve"]


@pytest.mark.parametrize("shell", SHELLS)
def test_a_failed_preparation_with_skip_fetch_stops_with_its_exit_code(shell, bin_dir):
    r = run(shell, bin_dir, "strata", "serve", INIT_RC="1", STRATA_SKIP_FETCH="1")
    assert r.stdout == "" and r.order == ["strata init"]  # the server is not started
    assert r.stderr == ran("strata", "init") + "[strata] the database could not be prepared (exit 1)\n"
    assert r.returncode == 1


@pytest.mark.parametrize("shell", SHELLS)
@pytest.mark.parametrize("skip", ["0", "1"])
def test_another_copy_holding_the_data_starts_on_standby(shell, bin_dir, skip):
    r = run(shell, bin_dir, "strata", "serve", INIT_RC="3", STRATA_SKIP_FETCH=skip)
    init = ran("strata", "init") if skip == "1" else ran("strata", "init", "--fetch")
    assert r.stdout == ran("strata", "serve")
    assert r.stderr == init + "[strata] another copy of Strata holds this data directory: starting on standby\n"
    assert r.returncode == 0 and r.order == ["strata init", "strata serve"]


# ----------------------------------------------------------------------------- setup: an environment that does not work any more (V14)
@pytest.mark.parametrize("works", [True, False])
def test_setup_puts_an_environment_whose_python_does_not_run_aside(tmp_path, works):
    """Only the first lines of scripts/setup.sh are run here, up to where it would install anything."""
    head = (Path(__file__).resolve().parents[2] / "scripts" / "setup.sh").read_text().split("if command -v uv")[0]
    assert "install" not in "".join(line for line in head.splitlines() if not line.startswith("#"))
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "setup.sh").write_text(head)
    (tmp_path / ".env.example").write_text("")
    python = tmp_path / "backend" / ".venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text("#!/bin/sh\nexit 0\n" if works else "#!/nowhere/python3.12\n")
    python.chmod(0o755)
    r = subprocess.run(["bash", str(tmp_path / "scripts" / "setup.sh")], capture_output=True, text=True, timeout=30)
    aside = list((tmp_path / "backend").glob(".venv-not-working-*"))
    assert r.returncode == 0, r.stderr
    assert python.exists() is works and len(aside) == (0 if works else 1)
    assert ("was put aside as backend/.venv-not-working-" in r.stdout) is not works
