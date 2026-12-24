"""V12.1: the Claude Code changes made for the Mac application (strata.ai.claude_code, POST /api/ask/sign-in).

What is checked here: where the claude program is looked for when the server has the bare PATH of a program the system
started, the environment the program is given, whether Strata offers to open Claude Code's own sign-in, the command file
that sign-in writes and the program that opens it, who may ask for that window, the reworded sentences of a failed turn, and
the line a failed turn prints to the server's output.

Nothing here runs the real claude program or the real opener (which would open a Terminal window). The programs are
stand-ins written into each test's own folder: the one of tests/test_v12_claude_code.py, and a smaller one named "claude"
that calls itself Claude Code, says whether it is signed in from a file, and records that "auth login" was started.
"""
from __future__ import annotations

import json
import os
import pwd
import re
import stat
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from strata.ai import claude_code as CC
from tests.test_v12_claude_code import cc, configure, make_standin, wait  # noqa: F401  (cc is a fixture)
from tests.test_v2_research import tmp_settings  # noqa: F401  (fixture)

SYSTEM_PATH = "/usr/bin:/bin:/usr/sbin:/sbin"

# The second stand-in: named "claude", it calls itself Claude Code and does nothing else of the real program's.
CLAUDE = r'''#!{python}
"""A stand-in named claude for the sign-in tests. Never the real program."""
import json, os, sys
here = os.path.dirname(os.path.abspath(__file__))
args = sys.argv[1:]
if args[:1] == ["--version"]:
    print("9.9.9 (Claude Code)")
    sys.exit(0)
if args[:2] == ["auth", "status"]:
    li = open(os.path.join(here, "signed_in")).read().strip() == "yes"
    print(json.dumps({"loggedIn": li}))
    sys.exit(0 if li else 1)
with open(os.path.join(here, "called.jsonl"), "a") as f:
    f.write(json.dumps({"args": args}) + "\n")
sys.exit(0)
'''

# The opener stand-in: records the file it was given and the environment it was started with, then ends as told.
RECORDER = r'''import json, os, sys
here = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(here, "opened.jsonl"), "a") as f:
    f.write(json.dumps({"args": sys.argv[1:], "env": dict(os.environ)}) + "\n")
sys.exit(int(open(os.path.join(here, "exit_code")).read().strip() or 0))
'''

# A folder name a shell would take apart, or run part of, if the program's path were not one quoted word.
ODD_FOLDER = "odd dir 'quoted' $(touch dollar_ran) ;touch semi_ran"


def write_claude(folder: Path, signed_in: bool = True) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / "claude"
    p.write_text(CLAUDE.replace("{python}", sys.executable))
    p.chmod(0o755)
    set_signed_in(folder, signed_in)
    return p


def set_signed_in(folder: Path, yes: bool) -> None:
    (folder / "signed_in").write_text("yes" if yes else "no")


def plain_exe(folder: Path, name: str = "claude") -> Path:
    """An executable file that is never run: find_program only looks at files."""
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / name
    p.write_text("#!/bin/sh\nexit 0\n")
    p.chmod(0o755)
    return p


def opened(folder: Path) -> list[dict]:
    f = folder / "opened.jsonl"
    return [json.loads(x) for x in f.read_text().splitlines()] if f.exists() else []


def tree(root: Path) -> set[str]:
    return {str(p.relative_to(root)) for p in root.rglob("*")}


@pytest.fixture
def signin(tmp_settings, monkeypatch):  # noqa: F811
    """Online, on a Mac (as far as Strata can tell), with the "claude" stand-in named in claude_code.path in a folder with an
    awkward name, and the opener replaced by a recorder. Yields a namespace of the places involved."""
    from strata.api.settings import set_setting
    monkeypatch.delenv("STRATA_OFFLINE", raising=False)
    monkeypatch.setattr(CC, "_mac", lambda: True)
    folder = tmp_settings / ODD_FOLDER
    prog = write_claude(folder, signed_in=False)
    set_setting("claude_code.path", str(prog))
    rec = tmp_settings / "opener"
    rec.mkdir()
    (rec / "recorder.py").write_text(RECORDER)
    (rec / "exit_code").write_text("0")
    monkeypatch.setattr(CC, "OPENER", [sys.executable, str(rec / "recorder.py")])
    CC.forget_status()
    CC._remove_sign_in_folder()  # a sign-in folder left by an earlier test of this process

    class Places:
        data = tmp_settings
        standin = folder
        program = prog
        opener = rec
    yield Places
    CC.forget_status()
    CC._remove_sign_in_folder()


# ----------------------------------------------------------------------------- C1: finding the program
@pytest.fixture
def bare(tmp_settings, monkeypatch):  # noqa: F811
    """The setting empty, HOME a temporary folder, and a PATH whose only folder holds no claude: a server started by the Mac
    application sees little more than this."""
    from strata.api.settings import set_setting
    set_setting("claude_code.path", "")
    home = tmp_settings / "home"
    home.mkdir()
    empty = tmp_settings / "emptybin"
    empty.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("PATH", str(empty))
    assert Path.home() == home
    # only the folders under the temporary home: a claude installed on this computer (/opt/homebrew/bin, /usr/local/bin)
    # must not decide what these tests find
    import strata.desktop
    real = strata.desktop.tool_dirs
    monkeypatch.setattr(strata.desktop, "tool_dirs", lambda: [d for d in real() if d.is_relative_to(home)])
    assert all(d.is_relative_to(home) for d in CC.usual_places())
    return home


def test_with_no_setting_and_no_claude_on_path_the_program_is_found_in_the_local_bin_folder(bare):
    assert CC.find_program() is None
    p = plain_exe(bare / ".local" / "bin")
    assert CC.find_program() == str(p)


def test_the_usual_places_are_tried_in_their_order(bare):
    """Every home folder of the usual places holds a claude; each is found while every one before it is taken away. The
    folders of Node's version manager are tried newest version first."""
    order = [bare / ".local" / "bin", bare / ".claude" / "local", bare / "Library" / "pnpm", bare / ".volta" / "bin",
             bare / ".npm-global" / "bin", bare / ".bun" / "bin", bare / ".nvm" / "versions" / "node" / "v20.1.0" / "bin",
             bare / ".nvm" / "versions" / "node" / "v9.0.0" / "bin"]
    made = [plain_exe(d) for d in order]
    for p in made:
        assert CC.find_program() == str(p)
        p.unlink()
    assert CC.find_program() is None


def test_a_program_only_in_a_node_version_folder_is_found(bare):
    p = plain_exe(bare / ".nvm" / "versions" / "node" / "v20.1.0" / "bin")
    assert CC.find_program() == str(p)


def test_a_claude_on_path_wins_over_the_usual_places(bare, tmp_settings, monkeypatch):  # noqa: F811
    plain_exe(bare / ".local" / "bin")
    on_path = plain_exe(tmp_settings / "pathbin")
    monkeypatch.setenv("PATH", str(tmp_settings / "pathbin"))
    assert CC.find_program() == str(on_path)


def test_the_setting_wins_over_everything_and_a_missing_one_means_not_found(bare, tmp_settings, monkeypatch):  # noqa: F811
    from strata.api.settings import set_setting
    plain_exe(bare / ".local" / "bin")
    plain_exe(tmp_settings / "pathbin")
    monkeypatch.setenv("PATH", str(tmp_settings / "pathbin"))
    named = plain_exe(tmp_settings / "chosen", "my-claude")
    set_setting("claude_code.path", str(named))
    assert CC.find_program() == str(named)
    set_setting("claude_code.path", str(tmp_settings / "chosen" / "gone"))
    assert CC.find_program() is None, "no silent fallback to another program when the named one is missing"


def test_a_directory_named_claude_or_a_file_that_is_not_executable_is_not_taken(bare, tmp_settings, monkeypatch):  # noqa: F811
    (bare / ".local" / "bin" / "claude").mkdir(parents=True)
    not_exe = bare / ".claude" / "local" / "claude"
    not_exe.parent.mkdir(parents=True)
    not_exe.write_text("#!/bin/sh\nexit 0\n")
    not_exe.chmod(0o644)
    (tmp_settings / "emptybin" / "claude").mkdir()
    assert CC.find_program() is None
    good = plain_exe(bare / "Library" / "pnpm")
    assert CC.find_program() == str(good)


# ----------------------------------------------------------------------------- C2: the child's environment
CREDENTIALS = {"ANTHROPIC_API_KEY": "x", "ANTHROPIC_BASE_URL": "y", "CLAUDE_CODE_OAUTH_TOKEN": "z", "CLAUDECODE": "1",
               "CLAUDE_CONFIG_DIR": "/c", "MY_SECRET_TOKEN": "s", "ALPACA_API_KEY": "a", "db_password": "p", "GH_AUTH": "g"}


def test_who_the_user_is_is_always_in_the_childs_environment_even_when_the_base_has_none_of_it():
    me = pwd.getpwuid(os.getuid())
    env = CC.child_env({"PATH": "/bin", "LANG": "C", **CREDENTIALS})
    assert env["HOME"] == me.pw_dir and env["USER"] == me.pw_name and env["LOGNAME"] == me.pw_name
    assert env == {"PATH": "/bin", "LANG": "C", "HOME": me.pw_dir, "USER": me.pw_name, "LOGNAME": me.pw_name,
                   "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1", "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",
                   "MAX_MCP_OUTPUT_TOKENS": "60000"}, "every credential is still removed"  # V14: and a long page of trades is read whole


def test_values_already_in_the_base_environment_are_kept():
    env = CC.child_env({"PATH": "/bin", "HOME": "/h", "USER": "u", **CREDENTIALS})
    assert env["HOME"] == "/h" and env["USER"] == "u" and env["LOGNAME"] == "u"
    env = CC.child_env({"PATH": "/bin", "HOME": "/h", "USER": "u", "LOGNAME": "l"})
    assert (env["HOME"], env["USER"], env["LOGNAME"]) == ("/h", "u", "l")
    assert not set(CREDENTIALS) & set(CC.child_env({"HOME": "/h", **CREDENTIALS}))


def test_the_programs_folder_is_added_to_path_once_and_only_when_a_program_is_named():
    base = {"PATH": "/a:/b", "HOME": "/h", "USER": "u", "LOGNAME": "u"}
    assert CC.child_env(base)["PATH"] == "/a:/b"
    assert CC.child_env(base, program="/x/y/claude")["PATH"] == "/a:/b:/x/y"
    assert CC.child_env(base, program="/b/claude")["PATH"] == "/a:/b", "a folder already there is not added again"
    assert CC.child_env({**base, "PATH": "/a:/b:/x/y"}, program="/x/y/claude")["PATH"] == "/a:/b:/x/y"
    assert CC.child_env({"HOME": "/h", "USER": "u", "LOGNAME": "u"}, program="/x/y/claude")["PATH"] == "/x/y"
    assert base == {"PATH": "/a:/b", "HOME": "/h", "USER": "u", "LOGNAME": "u"}, "the base is not changed"


# ----------------------------------------------------------------------------- C3: status and sign_in_here
def test_status_offers_the_sign_in_only_on_a_mac(signin, monkeypatch):
    assert CC.status()["sign_in_here"] is True
    monkeypatch.setattr(CC, "_mac", lambda: False)
    CC.forget_status()
    assert CC.status()["sign_in_here"] is False


def test_status_does_not_offer_the_sign_in_offline(signin, monkeypatch):
    monkeypatch.setenv("STRATA_OFFLINE", "1")
    s = CC.status()
    assert s["sign_in_here"] is False and s["claude_code"]["found"] is True and "offline" in s["claude_code"]["problem"]


def test_status_does_not_offer_the_sign_in_for_a_program_that_is_not_claude_code(signin):
    from strata.api.settings import set_setting
    other = signin.data / "other"
    other.mkdir()
    set_setting("claude_code.path", str(make_standin(other)))  # says "9.9.9 (Stand-in)"
    CC.forget_status()
    s = CC.status()
    assert s["claude_code"]["found"] is True and s["claude_code"]["version"] == "9.9.9 (Stand-in)" and s["sign_in_here"] is False


def test_status_has_five_keys_and_offers_the_sign_in_for_claude_code_on_a_mac(signin):
    set_signed_in(signin.standin, True)
    s = CC.status()
    assert set(s) == {"engine", "claude_code", "chosen", "sign_in_here", "otherwise"}  # V14 added the last one
    assert s["sign_in_here"] is True and s["claude_code"]["version"] == "9.9.9 (Claude Code)" and s["claude_code"]["ready"] is True


def test_when_not_signed_in_what_to_do_follows_whether_the_sign_in_can_be_opened_here(signin, monkeypatch):
    s = CC.status()
    assert s["claude_code"]["signed_in"] is False and s["claude_code"]["ready"] is False
    assert s["claude_code"]["what_to_do"] == CC.WHAT_TO_DO_SIGN_IN_HERE
    assert s["claude_code"]["what_to_do"].startswith("Press Sign in to Claude")
    monkeypatch.setattr(CC, "_mac", lambda: False)
    CC.forget_status()
    s = CC.status()
    assert s["claude_code"]["what_to_do"] == "Open a terminal, run claude, and sign in there. Strata never asks for your login."


def test_a_configured_path_that_is_not_executable_is_named_under_settings_not_by_its_key(signin):
    from strata.api.settings import set_setting
    f = signin.data / "not-executable"
    f.write_text("#!/bin/sh\n")
    f.chmod(0o644)
    set_setting("claude_code.path", str(f))
    s = CC.status()
    cc_ = s["claude_code"]
    assert cc_["found"] is False and s["sign_in_here"] is False
    assert "under Settings" in cc_["problem"] and "claude_code.path" not in cc_["problem"] and "not an executable file" in cc_["problem"]
    assert "claude_code.path" not in cc_["what_to_do"] and "under Settings" in cc_["what_to_do"]


# ----------------------------------------------------------------------------- C4: opening the sign-in
def test_the_sign_in_writes_an_owner_only_command_file_that_runs_exactly_the_program_and_hands_it_to_the_opener(signin, monkeypatch):
    monkeypatch.setenv("STRATA_DESKTOP", "1")
    monkeypatch.setenv("STRATA_DATA_DIR", str(signin.data))
    monkeypatch.setenv("FAKE_PROVIDER_KEY", "planted-value-must-not-reach-the-opener")
    assert CC.status()["claude_code"]["signed_in"] is False
    set_signed_in(signin.standin, True)
    assert CC.status()["claude_code"]["signed_in"] is False, "remembered for a minute"

    r = CC.open_sign_in()
    assert r["opened"] is True and r["message"].startswith("Claude Code's sign-in is open in a Terminal window.")

    script = CC._sign_in_folder / CC.SIGN_IN_FILE
    assert script.is_file() and stat.S_IMODE(script.stat().st_mode) == 0o700
    assert not (signin.data / "claude_code" / CC.SIGN_IN_FILE).exists(), "never in the data folder a container may share"
    text = script.read_text()
    assert text.startswith("#!/bin/sh\n")
    import shlex
    assert shlex.quote(str(signin.program)) + " auth login\n" in text
    assert not [p.name for p in script.parent.iterdir() if p.name.endswith(".tmp")]

    calls = opened(signin.opener)
    assert len(calls) == 1 and calls[0]["args"] == [str(script)], "the opener was given exactly the command file"
    env = calls[0]["env"]
    assert env.get("HOME") and env.get("USER") and env["PATH"] == SYSTEM_PATH
    assert not {"STRATA_DESKTOP", "STRATA_DATA_DIR", "FAKE_PROVIDER_KEY"} & set(env)

    assert CC.status()["claude_code"]["signed_in"] is True, "the remembered answer was forgotten: the program was asked again"

    assert sorted(p.name for p in script.parent.iterdir()) == [CC.SIGN_IN_FILE]

    # what the file does when Terminal runs it: exactly the stand-in, with "auth login", and nothing else
    before = tree(signin.data)
    done = subprocess.run(["/bin/sh", str(script)], cwd=str(signin.data), capture_output=True, text=True, timeout=30,
                          env={"PATH": "/usr/bin:/bin", "HOME": str(signin.data), "TERM": "dumb"}, stdin=subprocess.DEVNULL)
    assert done.returncode == 0, done.stderr
    called = [json.loads(x) for x in (signin.standin / "called.jsonl").read_text().splitlines()]
    assert called == [{"args": ["auth", "login"]}]
    assert tree(signin.data) - before == {str((signin.standin / "called.jsonl").relative_to(signin.data))}
    assert not list(signin.data.rglob("dollar_ran")) and not list(signin.data.rglob("semi_ran"))
    assert "close this window" in done.stdout


def test_where_the_sign_in_cannot_be_opened_here_nothing_is_written_or_opened(signin, monkeypatch):
    monkeypatch.setattr(CC, "_mac", lambda: False)
    r = CC.open_sign_in()
    assert r == {"opened": False, "message": CC.WHAT_TO_DO_SIGN_IN}
    assert not (signin.data / "claude_code" / CC.SIGN_IN_FILE).exists() and CC._sign_in_folder is None
    assert opened(signin.opener) == []


def test_the_sign_in_file_lies_in_a_new_private_temporary_folder_and_the_previous_one_is_removed(signin):
    import tempfile
    assert CC.open_sign_in()["opened"] is True
    first = CC._sign_in_folder
    assert first.name.startswith(CC.SIGN_IN_PREFIX) and first.parent == Path(tempfile.gettempdir())
    assert stat.S_IMODE(first.stat().st_mode) == 0o700 and first.stat().st_uid == os.getuid()
    assert not first.is_relative_to(signin.data)
    assert CC.open_sign_in()["opened"] is True
    second = CC._sign_in_folder
    assert second != first and not first.exists(), "the previous sign-in's folder was removed"
    assert (second / CC.SIGN_IN_FILE).is_file()
    assert [c["args"] for c in opened(signin.opener)] == [[str(first / CC.SIGN_IN_FILE)], [str(second / CC.SIGN_IN_FILE)]]


def test_the_sign_in_file_is_created_new_and_never_through_a_link(signin, tmp_path, monkeypatch):
    import tempfile
    target = tmp_path / "elsewhere.txt"
    target.write_text("keep me")
    made = tmp_path / "made"
    made.mkdir(mode=0o700)
    (made / CC.SIGN_IN_FILE).symlink_to(target)  # a name already taken by a link: the file is not written through it
    monkeypatch.setattr(tempfile, "mkdtemp", lambda prefix=None: str(made))
    r = CC.open_sign_in()
    assert r["opened"] is False and r["message"].startswith("The sign-in window could not be opened (FileExistsError)")
    assert target.read_text() == "keep me" and opened(signin.opener) == []
    assert CC._sign_in_folder is None and not made.exists(), "the folder made for this sign-in is removed when nothing was opened"


@pytest.mark.parametrize("how", ["exits_with_1", "does_not_exist"])
def test_an_opener_that_fails_reports_it_and_leaves_no_temporary_file(signin, monkeypatch, how):
    if how == "exits_with_1":
        (signin.opener / "exit_code").write_text("1")
    else:
        monkeypatch.setattr(CC, "OPENER", [str(signin.opener / "no-such-opener")])
    r = CC.open_sign_in()
    assert r["opened"] is False and r["message"].startswith("The sign-in window could not be opened")
    assert r["message"].endswith(CC.WHAT_TO_DO_SIGN_IN)
    assert CC._sign_in_folder is None, "the folder of a sign-in that opened nothing is removed"
    assert len(opened(signin.opener)) == (1 if how == "exits_with_1" else 0)


# ----------------------------------------------------------------------------- C5: who may ask for the window
@pytest.fixture
def client(signin):
    from strata.api.app import app
    return TestClient(app)


@pytest.mark.parametrize("origin", [None, "http://testserver", "http://localhost:5199", "http://127.0.0.1:5199"])
def test_the_sign_in_route_opens_the_window_for_strata_s_own_page_or_no_browser(client, signin, origin):
    from strata.config import get_settings
    if origin and origin.endswith(":5199"):
        assert origin in get_settings().cors_origins
    headers = {"Origin": origin} if origin else {}
    r = client.post("/api/ask/sign-in", headers=headers)
    assert r.status_code == 200 and r.json()["opened"] is True
    assert len(opened(signin.opener)) == 1


@pytest.mark.parametrize("origin", ["http://127.0.0.1:9999", "http://localhost:3000", "http://localhost:5173", "https://testserver"])
def test_the_sign_in_route_refuses_a_page_of_another_program_of_this_computer(client, signin, origin):
    """http://localhost:5173 is any Vite project's development page, not Strata's (V13: no longer in the default
    STRATA_CORS_ORIGINS, and a page of this computer on another port is refused by the general guard before the route);
    https://testserver is this server's host under another scheme, which the route itself refuses."""
    r = client.post("/api/ask/sign-in", headers={"Origin": origin})
    assert r.status_code == 403
    assert ("only opened for Strata's own page" if origin == "https://testserver" else "another site") in r.json()["detail"]
    assert opened(signin.opener) == [] and not (signin.data / "claude_code" / CC.SIGN_IN_FILE).exists()


def test_the_sign_in_route_refuses_another_site_by_the_general_guard(client, signin):
    r = client.post("/api/ask/sign-in", headers={"Origin": "https://evil.example"})
    assert r.status_code == 403 and "another site" in r.json()["detail"]
    assert opened(signin.opener) == []


# ----------------------------------------------------------------------------- C6: the sentences of a failed turn
def test_not_signed_in_points_at_the_sign_in_button_only_where_it_can_be_opened(monkeypatch):
    monkeypatch.setattr(CC, "sign_in_here", lambda program=None: True)
    assert CC._error("not_signed_in")["what_to_do"] == CC.WHAT_TO_DO_SIGN_IN_HERE
    monkeypatch.setattr(CC, "sign_in_here", lambda program=None: False)
    e = CC._error("not_signed_in")
    assert e["what_to_do"] == CC.WHAT_TO_DO_SIGN_IN and e["message"] == "Claude Code is not signed in on this computer."


@pytest.mark.parametrize("kind", ["tools_unavailable", "failed"])
def test_a_failed_turn_points_at_the_log_where_the_owner_can_find_it(monkeypatch, kind):
    monkeypatch.setenv("STRATA_DESKTOP", "1")
    w = CC._error(kind, "something")["what_to_do"]
    assert "Strata's log" in w and "Strata menu, View Diagnostic Logs" in w and "strata serve" not in w
    monkeypatch.delenv("STRATA_DESKTOP")
    w = CC._error(kind, "something")["what_to_do"]
    assert "Strata's log" in w and "the output of strata serve" in w and "View Diagnostic Logs" not in w
    assert not w.startswith("Check that") and "run claude in a terminal" not in w, "a command is no longer the only way"


def _claude_code_in_settings() -> str:
    """The line of the Settings page behind which Claude Code's own settings are, read from the page itself."""
    page = (Path(__file__).parents[2] / "frontend/src/app/settings/SettingsPage.tsx").read_text()
    assert 'label="Time limit for one answer"' in page and 'label="Claude Code program"' in page
    return re.search(r'q="(Claude Code: [^"]+)"', page).group(1)


def test_a_timeout_names_the_time_limit_under_settings_and_no_settings_key():
    e = CC._error("timeout", minutes=30)
    assert e["message"] == "The answer took longer than 30 minutes, so it was stopped."
    assert "time limit" in e["what_to_do"] and "under Settings" in e["what_to_do"] and "claude_code." not in e["what_to_do"]
    assert f"Settings ({_claude_code_in_settings()})" in e["what_to_do"], "the line as the Settings page has it"


def test_the_install_sentence_names_the_settings_panel_as_the_page_calls_it():
    assert f"Settings ({_claude_code_in_settings()})" in CC.WHAT_TO_DO_INSTALL and "AI interpreter" not in CC.WHAT_TO_DO_INSTALL


def test_the_usage_limit_sentence_is_unchanged():
    e = CC._error("usage_limit", reset="9:00 on Monday")
    assert e == {"kind": "usage_limit", "message": "The usage limit of your Claude plan has been reached. It resets at 9:00 on Monday.",
                 "what_to_do": "Wait until the limit resets, then ask again."}
    assert CC._error("usage_limit")["message"] == "The usage limit of your Claude plan has been reached."


# ----------------------------------------------------------------------------- C7: the line in the server's output
def test_a_failed_turn_prints_one_line_to_the_servers_output_with_no_secret(cc, capfd):  # noqa: F811
    configure(cc, mode="crash")  # the stand-in says a key-shaped token and an e-mail address on its error output
    capfd.readouterr()
    t = wait(CC.start("question")["conversation"])["turns"][0]
    assert t["status"] == "failed" and t["error"]["kind"] == "failed"
    out = capfd.readouterr().out
    lines = [x for x in out.splitlines() if x.startswith("[strata] Claude Code: turn")]
    assert len(lines) == 1 and "ended as failed" in lines[0] and "Fatal: request failed" in lines[0]
    for secret in ("sk-ant", "abcdefghijklmnopqrstuvwxyz0123", "owner@example.com", "example.com"):
        assert secret not in out, secret
