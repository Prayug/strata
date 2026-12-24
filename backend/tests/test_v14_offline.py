"""V14, offline mode: nothing is asked of another computer, on any surface, and no key is looked up in order to ask.

The rest of the suite runs offline with stand-ins in the providers' places (conftest: offline.stand_ins). Here that is off, as in
the application, a planted key is there to be found, and two lists are kept: the keys that were looked up, and the other computers
that something tried to reach (the net below every library stops those before a packet is sent; a surface must not need it).

None of these tests can reach another computer or start an installer, also on code whose guard is missing: the net is tried with
addresses of this computer that it is told to take for another one, a child process only announces what it would do (sys.audit does
nothing by itself), an installer is replaced before it is asked for, and conftest.py has a last line of its own under everything."""
from __future__ import annotations

import ast
import json
import os
import re
import socket
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from strata.core import offline
from tests.test_v2_research import tmp_settings  # noqa: F401
from tests.test_v121_desktop import _frontend, repo, repos, standin  # noqa: F401

PKG = Path(offline.__file__).resolve().parents[1]
SENTENCE = re.compile(r"Strata is in offline mode, so .+ (was not started|was not asked) and nothing was sent\.?")


class Seen:
    def __init__(self):
        self.keys: list[str] = []
        self.reached: list[str] = []

    def nothing(self) -> bool:
        return self.keys == [] and self.reached == []


@pytest.fixture(autouse=True)
def _a_command_run_here_leaves_no_wait_behind(monkeypatch):
    """cli.main sets how long a command waits for a data folder that is held: in this process that would hold for every later test."""
    from strata.core import instance
    monkeypatch.setattr(instance, "DEFAULT_WAIT", 0.0)


@pytest.fixture
def as_the_app(tmp_settings, monkeypatch):  # noqa: F811
    monkeypatch.setenv("STRATA_OFFLINE", "1")
    monkeypatch.setattr(offline, "stand_ins", False)
    from strata.api import settings as ST
    seen = Seen()
    monkeypatch.setattr(ST, "_lookup", lambda name, *a, **k: (seen.keys.append(name), "planted-key")[1])
    here = offline.here
    monkeypatch.setattr(offline, "here", lambda host: here(host) or (seen.reached.append(str(host)), False)[1])
    return seen


@pytest.fixture
def client(as_the_app):
    from fastapi.testclient import TestClient

    from strata.api.app import app
    c = TestClient(app, client=("127.0.0.1", 50000), base_url="http://127.0.0.1:8765")
    as_the_app.keys.clear()
    return c


def _runs() -> int:
    from strata.api import db
    with db.connect() as con:
        return con.execute("SELECT COUNT(*) FROM runs").fetchone()[0]


# ----------------------------------------------------------------------------- the pages
@pytest.mark.parametrize("body", ["empty", "none"])
@pytest.mark.parametrize("method,path", sorted(offline.ROUTES))
def test_a_request_that_would_ask_a_provider_is_refused_before_anything_else(client, as_the_app, method, path, body):
    before = _runs()
    r = client.request(method, path.replace("{sym}", "SPY").replace("{rid}", "abc"), json={} if method == "POST" and body == "empty" else None)
    assert r.status_code == 409 and r.json()["offline"] is True, (path, r.status_code, r.text[:200])  # before the body is even read
    assert SENTENCE.fullmatch(r.json()["detail"]) and offline.ROUTES[(method, path)] in r.json()["detail"]
    assert as_the_app.nothing(), "a key was looked up, or a connection tried, for a request that is not made"
    assert _runs() == before, "no run is recorded for it"


def test_every_refused_request_is_one_the_server_has(client):
    from strata.api.app import app
    have = {(m.upper(), p) for p, by in app.openapi()["paths"].items() for m in by}
    assert set(offline.ROUTES) <= have, set(offline.ROUTES) - have


def test_the_provider_table_says_offline_on_every_row_and_looks_up_no_key(client, as_the_app):
    rows = client.get("/api/data/providers", params={"check": "true"}).json()
    assert len(rows) >= 3 and all(r["label"] and r["status"]["ok"] is False and SENTENCE.fullmatch(r["status"]["message"]) for r in rows)
    assert as_the_app.nothing()


def test_every_source_card_says_it_was_not_asked_so_that_its_buttons_are_off(client, as_the_app):
    rows = client.get("/api/data/sources").json()
    assert len(rows) >= 5 and all(r["available"] is False and r["label"] in r["status"] and SENTENCE.fullmatch(r["status"]) for r in rows)
    assert as_the_app.nothing()


def test_testing_a_model_answers_with_the_sentence_where_the_page_shows_an_error(client, as_the_app):
    from strata.ai import llm
    for p in sorted(llm.HOSTED):
        for r in (client.post("/api/settings/llm/test", json={"provider": p}), client.get("/api/settings/llm/models", params={"provider": p})):
            d = r.json()
            assert r.status_code == 200 and d["ok"] is False and SENTENCE.fullmatch(d["error"]) and llm.PROVIDERS[p]["label"] in d["error"]
    assert as_the_app.nothing()


def test_the_health_answer_says_whether_offline_mode_is_on(client, monkeypatch):
    assert client.get("/api/health").json()["offline"] is True
    monkeypatch.delenv("STRATA_OFFLINE")
    assert client.get("/api/health").json()["offline"] is False


def test_the_evaluation_with_a_language_model_is_refused_and_the_one_without_is_not(client, as_the_app, monkeypatch):
    from strata.api import app as A
    before = _runs()
    r = client.post("/api/ai/evaluation", params={"llm": "true"})
    assert r.status_code == 409 and "language model" in r.json()["detail"] and _runs() == before
    started = []
    monkeypatch.setattr(A, "jobs", type("Jobs", (), {"submit": lambda self, rid, kind, payload: started.append((kind, payload))})())
    assert client.post("/api/ai/evaluation").status_code == 200 and started and started[0][0] == "nl_eval"
    assert as_the_app.nothing()


# ----------------------------------------------------------------------------- jobs, the schedule, models
@pytest.mark.parametrize("kind", [*sorted(offline.JOBS), "nl_eval"])
def test_a_job_that_would_ask_a_provider_is_refused_in_its_own_process_too(as_the_app, kind):
    from strata.api import tasks
    with pytest.raises(offline.Offline) as e:
        tasks.execute("r1", kind, {"llm": True}, lambda *a, **k: None, lambda: False)
    assert SENTENCE.fullmatch(str(e.value)) and as_the_app.nothing()


def test_the_collectors_own_schedule_leaves_no_trace(as_the_app, monkeypatch):
    from strata.collector import service as CS
    CS.save_config({"enabled": True})
    monkeypatch.setattr(CS, "next_due", lambda *a, **k: (_ for _ in ()).throw(AssertionError("the schedule was looked at")))

    class Jobs:
        def submit(self, *a):
            raise AssertionError("a cycle was started")
    before = _runs()
    assert CS.Scheduler(Jobs()).tick() is None and _runs() == before and CS.history(5) == []
    with pytest.raises(offline.Offline):
        CS.run_once()
    assert CS.history(5) == [] and as_the_app.nothing(), "no cycle is recorded, so no attempt counts against a session"


def test_hosted_models_are_refused_before_their_key_and_a_typed_question_uses_the_built_in_reader(as_the_app):
    from strata.ai import llm
    for p in sorted(llm.HOSTED):
        for ask in (llm.list_models, llm.build):
            with pytest.raises(offline.Offline) as e:
                ask(p)
            assert isinstance(e.value, llm.LLMError)  # what every caller of a model already shows
    assert llm.active() is None and as_the_app.nothing()


class _Ollama(BaseHTTPRequestHandler):
    names: list[str] = []

    def do_GET(self):  # noqa: N802
        body = json.dumps({"models": [{"name": n} for n in self.names]}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


@pytest.fixture
def ollama():
    s = HTTPServer(("127.0.0.1", 0), _Ollama)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_port}"
    s.shutdown()
    s.server_close()


def test_a_model_on_this_computer_still_answers_offline_and_one_elsewhere_does_not(as_the_app, monkeypatch, ollama):
    from strata.ai import claude_code, llm
    chosen = {"llm.provider": "ollama", "llm.ollama_url": ollama, "llm.model.ollama": ""}
    monkeypatch.setattr(llm, "get_setting", lambda k, *a: chosen.get(k, ""))
    monkeypatch.setattr(llm, "_model_for", lambda p: "")
    _Ollama.names = ["qwen3:8b"]
    assert llm.active().name == "ollama:qwen3:8b" and as_the_app.nothing()
    assert claude_code.otherwise() == {"kind": "local", "name": "ollama:qwen3:8b", "paid": False}, "the page names who reads a question"
    _Ollama.names = ["gpt-oss:120b-cloud"]  # Ollama passes these on to its own servers
    with pytest.raises(offline.Offline, match="a model on another computer"):
        llm.active()
    for url in ("http://192.168.1.20:11434", "http://host.docker.internal:11434", "http://studio.local:11434"):
        chosen["llm.ollama_url"] = url
        assert llm.list_models("ollama") == []
        with pytest.raises(offline.Offline, match="a model on another computer"):
            llm.active()
    assert as_the_app.keys == []


def test_the_page_says_why_a_chosen_hosted_model_does_not_read_the_question(as_the_app, monkeypatch):
    from strata.ai import claude_code, llm
    monkeypatch.setattr(llm, "get_setting", lambda k, *a: {"llm.provider": "anthropic"}.get(k, ""))
    said = claude_code.otherwise()
    assert said["kind"] == "built_in" and said["paid"] is False and SENTENCE.fullmatch(said["problem"]) and as_the_app.nothing()


# ----------------------------------------------------------------------------- commands
ASKING = [["fetch"], ["fetch", "SPY", "--options"], ["init", "--fetch"], ["providers"], ["providers", "yahoo"], ["download", "alpaca", "bars_1m", "SPY"], ["access"], ["access", "databento", "--budget", "5"],
          ["hires", "abc"], ["validate"], ["ingest", "polygon", "SPY", "2026-01-02", "2026-01-05"], ["collect"], ["collect", "--once"], ["collect", "--daemon"], ["usecase", "--acquire"],
          ["options-audit", "SPY", "--verify", "3"], ["eval-nl", "--llm"]]


@pytest.mark.parametrize("args", ASKING, ids=" ".join)
def test_a_command_that_would_ask_a_provider_is_not_run(as_the_app, tmp_path, capsys, monkeypatch, args):
    from strata import cli
    untouched = tmp_path / "not-made"
    monkeypatch.setattr("time.sleep", lambda s: pytest.fail("the command went on to work and wait"))  # (a daemon waits for ever)
    with pytest.raises(SystemExit) as e:
        cli.main(["--data-dir", str(untouched), *args])
    said = capsys.readouterr()
    assert e.value.code == 3 and said.err.startswith("NOT RUN. ") and SENTENCE.fullmatch(said.err.strip().removeprefix("NOT RUN. "))
    assert as_the_app.nothing() and not untouched.exists(), "the data folder is not touched either"


@pytest.mark.parametrize("args", [["init"], ["collect", "--status"], ["usecase"], ["options-audit", "SPY"], ["futures", "list"]], ids=" ".join)
def test_a_command_that_works_on_this_computer_still_runs(as_the_app, tmp_path, capsys, args):
    from strata import cli
    try:
        cli.main(["--data-dir", str(tmp_path), *args])
    except SystemExit as e:
        assert e.code != 3, capsys.readouterr().err
    except LookupError as e:
        assert "no daily prices are stored" in str(e)  # it ran, on an empty store
    assert "offline mode" not in capsys.readouterr().err and as_the_app.reached == []


def test_the_bitcoin_download_command_is_refused_by_itself(as_the_app, tmp_path, capsys):
    from strata import cli
    with pytest.raises(SystemExit) as e:
        cli.main(["--data-dir", str(tmp_path), "futures", "fetch", "BTC"])
    assert e.value.code not in (0, None) and "offline mode" in "".join(capsys.readouterr()) and as_the_app.nothing()


def test_the_validation_no_longer_switches_offline_mode_off_for_itself(as_the_app, tmp_path):
    from strata.validate import run_validation
    with pytest.raises(offline.Offline):
        run_validation(tmp_path / "v", out=lambda *_: None)
    assert os.environ["STRATA_OFFLINE"] == "1" and not (tmp_path / "v").exists() and as_the_app.nothing()


# ----------------------------------------------------------------------------- git, pip, pnpm
@pytest.fixture
def programs_run(monkeypatch):
    """Every program the helper starts, with the environment it was given. Only git (on the test's own repositories) is really
    started: an installer is written down and answered for, so that a guard that is missing costs a failed test and not the
    developer's Python environment."""
    from strata import desktop as D
    ran: list[tuple[list[str], dict]] = []
    real = subprocess.run

    def run(cmd, *a, **k):
        ran.append(([str(c) for c in cmd], dict(k.get("env") or {})))
        return real(cmd, *a, **k) if Path(cmd[0]).name == "git" else subprocess.CompletedProcess(cmd, 0, "", "")
    monkeypatch.setattr(D.subprocess, "run", run)
    return ran


def test_checking_for_updates_does_not_ask_github_and_an_update_is_refused(repos, programs_run, monkeypatch):  # noqa: F811
    from strata import desktop as D
    monkeypatch.setattr(offline, "stand_ins", False)
    repos.commit(repos.origin, "A newer version", **{"backend/strata/x.py": "X = 2\n"})
    programs_run.clear()
    st = D.git_state()
    assert "offline mode" in st["sentence"] and "was not asked" in st["sentence"] and st["reached"] is False and st["action"] is None
    out = D.update()
    assert out["ok"] is False and out["changed"] is False and SENTENCE.fullmatch(out["sentence"])
    assert programs_run and all(cmd[0] == "git" and not {"fetch", "pull", "merge"} & set(cmd) for cmd, _ in programs_run), [c for c, _ in programs_run]
    assert all(env["GIT_ALLOW_PROTOCOL"] == "file" for _, env in programs_run), "and git itself is told to stay on this computer"


def test_installing_the_research_tools_is_refused(repo, programs_run, monkeypatch):  # noqa: F811
    from strata import desktop as D
    monkeypatch.setattr(offline, "stand_ins", False)
    out = D.install_tools()
    assert out["ok"] is False and SENTENCE.fullmatch(out["sentence"]) and programs_run == []


def test_the_pages_are_built_offline_with_what_is_installed_and_nothing_is_installed(repo, standin, monkeypatch):  # noqa: F811
    from strata import desktop as D
    monkeypatch.setattr(offline, "stand_ins", False)
    fe = _frontend(repo)
    assert D.interface()["state"] == "built"
    env = standin.calls()[-1]["env"]
    assert env["npm_config_offline"] == "true" and env["COREPACK_ENABLE_NETWORK"] == "0" and env["npm_config_manage_package_manager_versions"] == "false"
    package = fe / "package.json"
    package.write_text(package.read_text() + "\n")
    os.utime(package, None)
    before = len(standin.calls())
    out = D.interface()
    assert out["state"] == "kept" and out["ok"] is True and "offline mode" in out["detail"] and len(standin.calls()) == before


# ----------------------------------------------------------------------------- the switch
@pytest.mark.parametrize("value,on", [("1", True), ("true", True), ("True", True), (" YES ", True), ("on", True), ("1  # no network here", True), ("'1'", True), ("y", True),
                                      ("", False), ("0", False), ("no", False), ("off", False), ("False", False)])
def test_every_reader_of_the_switch_reads_it_the_same_way(monkeypatch, value, on):
    from strata.ai import claude_code
    from strata.data import fill
    from strata.data.providers import access
    from strata.futures import providers as fut
    from strata.research import pipeline
    monkeypatch.setenv("STRATA_OFFLINE", value)
    assert [f() for f in (offline.offline, claude_code._offline, fill.offline, access.offline, fut.offline, pipeline.offline)] == [on] * 6


def test_nothing_else_reads_the_switch():
    readers = [str(p.relative_to(PKG)) for p in PKG.rglob("*.py") if p.name != "offline.py" and re.search(r"(environ\.get|getenv)\(\s*[\"']STRATA_OFFLINE|environ\.pop\(\s*[\"']STRATA_OFFLINE", p.read_text())]
    assert readers == ["plan/jobs.py"], readers  # it reports the raw value, for a test of the worker's environment


def _python(code: str, cwd: Path, **env) -> subprocess.CompletedProcess:
    clean = {k: v for k, v in os.environ.items() if not k.startswith(("STRATA_", "NO_PROXY", "no_proxy"))}
    return subprocess.run([sys.executable, "-c", code], cwd=cwd, capture_output=True, text=True, timeout=120,
                          env={**clean, "PYTHONPATH": str(PKG.parent), "STRATA_SECRET_STORE": "file", "STRATA_DATA_DIR": str(cwd / "data"), **env})


# what the interpreter announces before a look-up: the net answers it, and no look-up is made even when there is no net
REACH = "import sys\ntry:\n    sys.audit('socket.getaddrinfo', 'provider.example', 443, 0, 0, 0); print('reached')\nexcept Exception as e:\n    print(type(e).__name__)\n"


def test_the_switch_in_the_settings_file_is_seen_by_whoever_asks_first(tmp_path):
    (tmp_path / ".env").write_text("STRATA_OFFLINE=1\n")
    r = _python("from strata.core import offline\nprint(offline.refused())\n" + REACH, tmp_path)
    assert r.stdout.split() == ["True", "Offline"], r.stderr
    # the installer itself is replaced before it is asked for: nothing is installed here even when the switch is missed
    r = _python("import json\nfrom strata import desktop\nran = []\ndesktop._run = lambda cmd, *a: (ran.append(cmd), (0, ''))[1]\n"
                "print(json.dumps([desktop.install_tools()['sentence'], ran]))", tmp_path)
    said, ran = json.loads(r.stdout)
    assert SENTENCE.fullmatch(said) and ran == [], r.stderr


@pytest.mark.parametrize("start", ["import strata.config", "import strata.mcp_server as m; m.seal_environment()", "import strata.api.app"])
def test_every_process_of_an_offline_copy_has_the_net_under_it(tmp_path, start):
    r = _python(f"{start}\n{REACH}", tmp_path, STRATA_OFFLINE="1")
    assert r.stdout.split() == ["Offline"], r.stderr


def test_a_process_that_is_not_offline_has_no_net(tmp_path):
    assert _python(f"import strata.config\n{REACH}", tmp_path).stdout.split() == ["reached"]  # (or the test above would show nothing)


# ----------------------------------------------------------------------------- the net
class _Recorder(BaseHTTPRequestHandler):
    seen: list[str] = []

    def do_GET(self):  # noqa: N802
        self.seen.append(self.path)
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"ok")

    def do_CONNECT(self):  # noqa: N802
        self.seen.append("CONNECT " + self.path)
        self.send_error(502)

    def log_message(self, *a):
        pass


@pytest.fixture
def recorder():
    """A server of this computer that writes down every request it gets."""
    _Recorder.seen = []
    s = HTTPServer(("127.0.0.1", 0), _Recorder)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s.server_port, _Recorder.seen
    s.shutdown()
    s.server_close()


def _get(lib, url: str) -> int:
    if lib == "urllib":
        import urllib.request
        with urllib.request.urlopen(url, timeout=5) as r:
            return r.status
    import importlib
    with importlib.import_module(lib).Client(timeout=5) as c:
        return c.get(url).status_code


LIBRARIES = ["httpx", "httpx2", "urllib"]  # httpx2 is under the Anthropic SDK


@pytest.mark.parametrize("lib", LIBRARIES)
def test_the_net_stops_every_library_before_the_other_computer_hears_of_it(monkeypatch, recorder, lib):
    port, seen = recorder
    monkeypatch.setenv("STRATA_OFFLINE", "1")
    assert _get(lib, f"http://127.0.0.1:{port}/here") == 200 and seen == ["/here"], "this computer stays reachable"
    monkeypatch.setattr(offline, "here", lambda host: False)  # the same server, taken for another computer
    for host in ("127.0.0.1", "localhost"):
        with pytest.raises(offline.Offline, match="a connection to another computer was refused and nothing was sent"):
            _get(lib, f"http://{host}:{port}/elsewhere")
    assert seen == ["/here"]
    monkeypatch.delenv("STRATA_OFFLINE")
    assert _get(lib, f"http://127.0.0.1:{port}/online") == 200, "asked again at every connection: refused only while the switch is on"


@pytest.mark.parametrize("lib", LIBRARIES)
def test_a_proxy_of_this_computer_is_not_used_to_carry_a_request_on(monkeypatch, recorder, lib):
    port, seen = recorder
    monkeypatch.setenv("STRATA_OFFLINE", "1")
    for name in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.setenv(name, f"http://127.0.0.1:{port}")
    offline.net()
    with pytest.raises(offline.Offline):
        _get(lib, "http://provider.example/v1")
    assert seen == []


@pytest.mark.parametrize("lib", ["httpx", "httpx2"])
def test_a_stand_in_for_a_provider_is_let_through(monkeypatch, lib):
    import importlib
    lib = importlib.import_module(lib)
    monkeypatch.setenv("STRATA_OFFLINE", "1")
    with lib.Client(transport=lib.MockTransport(lambda r: lib.Response(200, json={"ok": 1}))) as c:
        assert c.get("https://provider.example/v1").json() == {"ok": 1}


def _udp():
    return socket.socket(socket.AF_INET, socket.SOCK_DGRAM)


@pytest.mark.parametrize("way", [
    lambda: socket.getaddrinfo("localhost", 443), lambda: socket.gethostbyname("localhost"), lambda: socket.gethostbyname_ex("localhost"), lambda: socket.gethostbyaddr("127.0.0.1"),
    lambda: socket.getnameinfo(("127.0.0.1", 443), 0), lambda: socket.create_connection(("127.0.0.1", 9), timeout=1), lambda: socket.socket().connect_ex(("127.0.0.1", 9)),
    lambda: _udp().sendto(b"x", ("127.0.0.1", 9)), lambda: _udp().sendto(b"x", 0, ("127.0.0.1", 9)), lambda: _udp().sendmsg([b"x"], [], 0, ("127.0.0.1", 9)), lambda: _udp().connect(("127.0.0.1", 9))])
def test_the_net_hears_of_every_way_a_socket_reaches_out(monkeypatch, way):
    asked = []
    monkeypatch.setenv("STRATA_OFFLINE", "1")
    monkeypatch.setattr(offline, "here", lambda host: asked.append(host))  # taken for another computer
    with pytest.raises(offline.Offline) as e:
        way()
    assert asked and "127.0.0.1" not in str(e.value) and "localhost" not in str(e.value), "the sentence names no address"


@pytest.mark.parametrize("host,is_here", [("127.0.0.1", True), ("::1", True), ("::ffff:127.0.0.1", True), ("localhost", True), ("LOCALHOST.", True), ("strata.localhost", True), ("0.0.0.0", True), (b"localhost", True),
                                          ("", True), (None, True), ("10.0.0.2", False), ("192.168.1.5", False), ("host.docker.internal", False), ("studio.local", False), ("localhost.example.com", False),
                                          ("::ffff:8.8.8.8", False), ("fe80::1%en0", False)])
def test_which_addresses_are_this_computer(host, is_here):
    assert offline.here(host) is is_here


# ----------------------------------------------------------------------------- without a connection (the switch is off, the internet is gone)
import math  # noqa: E402
from datetime import date, datetime, timezone  # noqa: E402

import httpx  # noqa: E402
import polars as pl  # noqa: E402

from strata.core import calendar as cal  # noqa: E402
from strata.data.providers import sources as S  # noqa: E402

FRIDAY = date(2024, 3, 8)
NO_CONNECTION = "[Errno 8] nodename nor servname provided, or not known"


class Internet:
    """Yahoo, Cboe and Alpaca as stand-ins. `down` says of a request (its host, how many came before it) whether nobody answers;
    `waited` adds up what the code would have slept."""

    def __init__(self, down):
        self.down, self.asked, self.waited = down, [], 0.0

    def __call__(self, req: httpx.Request) -> httpx.Response:
        host, path, q = req.url.host, req.url.path, req.url.params
        n = len(self.asked)
        self.asked.append(host)
        if self.down(host, n):
            raise httpx.ConnectError(NO_CONNECTION, request=req)
        if "yahoo" in host:
            if path.endswith("/SPY") and q.get("range") == "5d":
                return httpx.Response(200, json={"chart": {"result": [{"meta": {}}], "error": None}})
            return httpx.Response(404, json={"chart": {"result": None, "error": {"description": "No data found, symbol may be delisted"}}})
        if path.endswith("/options/contracts"):
            a, b = date.fromisoformat(q["expiration_date_gte"]), date.fromisoformat(q["expiration_date_lte"])
            ks = range(math.ceil(float(q["strike_price_gte"])), math.floor(float(q["strike_price_lte"])) + 1)
            out = [{"symbol": S.occ_symbol("SPY", e, t[0].upper(), float(k)), "root_symbol": "SPY", "expiration_date": e.isoformat(), "strike_price": str(k), "type": t, "status": q["status"], "id": f"{e}-{k}-{t}",
                    "size": "100", "multiplier": "100", "style": "american", "deliverables": [{"type": "equity", "symbol": "SPY", "amount": "100"}]} for e in cal.trading_days(a, b) for k in ks for t in ("call", "put")]
            return httpx.Response(200, json={"option_contracts": out, "next_page_token": None})
        if "/options/bars" in path:
            d = datetime.fromisoformat(q["start"].replace("Z", "+00:00")).astimezone(cal.ET).date()
            bars = [{"t": datetime.combine(d, datetime.min.time(), cal.ET).replace(hour=h).astimezone(timezone.utc).isoformat().replace("+00:00", "Z"), "o": 2.0, "h": 2.1, "l": 1.9, "c": 2.0, "v": 10, "n": 3, "vw": 2.0} for h in (10, 12, 15)]
            return httpx.Response(200, json={"bars": {o: bars for o in q["symbols"].split(",")}, "next_page_token": None})
        return httpx.Response(404, json={"message": "nothing here"})


@pytest.fixture
def cycle(tmp_settings, monkeypatch):  # noqa: F811
    """run(down, provider): one cycle on a store that holds the daily closes, as the schedule starts it."""
    from strata.collector import service as CS
    from strata.data.store import MarketStore, SymbolMeta
    st = MarketStore()
    for sym in ("SPY", "QQQ"):
        st.upsert_symbol(SymbolMeta(symbol=sym, kind="etf", multiplier=100.0))
        st.write_daily(sym, pl.DataFrame([{"date": d, "open": 500.0, "high": 501.0, "low": 499.0, "close": 500.0, "volume": 1.0} for d in cal.trading_days(date(2024, 2, 1), date(2024, 3, 7))]), provider="yahoo")
    monkeypatch.setattr(S.Alpaca, "rate", 1e6)

    def run(down, provider="yahoo_options", key=False, today=FRIDAY, **config):
        net = Internet(down)
        monkeypatch.setattr(S, "_client", lambda: httpx.Client(transport=httpx.MockTransport(net)))
        monkeypatch.setattr(S.time, "sleep", lambda s: setattr(net, "waited", net.waited + s))
        monkeypatch.setattr(S.Alpaca, "_keys", lambda self: ("id", "secret") if key else ("", ""))
        CS.save_config({"enabled": True, "symbols": ["SPY", "QQQ"], "options": {"provider": provider, "dte": [0, 1], "strike_pct": 1.0}, **config})
        return CS.run_once(store=st, today=today, trigger="schedule"), net
    return run, CS, st


def _notes() -> list[str]:
    from strata.api import notify
    return [n["title"] + ": " + n["body"] for n in notify.listing()["notifications"]]


@pytest.mark.parametrize("provider,key,who", [("yahoo_options", False, "Yahoo Finance could not be reached"), ("alpaca", True, "neither Yahoo Finance nor Alpaca Market Data could be reached"),
                                              ("massive", True, "neither Yahoo Finance nor Alpaca Market Data could be reached")])
def test_without_a_connection_a_cycle_ends_in_seconds_counts_no_attempt_and_says_why(cycle, provider, key, who):
    run, CS, _ = cycle
    rep, net = run(lambda host, n: True, provider, key)
    assert net.waited <= 10 and len(net.asked) <= 6, f"{net.waited:.0f} s of waiting and {len(net.asked)} requests"
    assert CS.queue() == [], "no session counts as a failed attempt"
    assert rep["status"] == "skipped" and who in rep["notes"][0] and "no internet connection" in rep["notes"][0] and rep["errors"] == []
    assert "Error" not in rep["notes"][0] and "Errno" not in rep["notes"][0]
    assert CS.next_due(CS.load_config()) <= datetime.now(cal.ET), "it does not count as a cycle that was done"
    assert CS.history(1)[0]["report"]["notes"] == rep["notes"] and _notes() == [f"Collection did not run: {rep['notes'][0]}"]
    run(lambda host, n: True, provider, key)
    assert len(_notes()) == 1, "an hour later it is the same news: it is told once"


def test_a_connection_lost_during_a_cycle_ends_it_and_the_next_one_goes_on(cycle):
    run, CS, st = cycle
    first, net = run(lambda host, n: n >= 14, "alpaca", True, symbols=["SPY"], lookback_sessions=5)  # some answers arrive, then nobody answers
    assert first["status"] == "error" and "What had arrived is kept" in first["notes"][0], first
    assert net.waited <= 30 and len(net.asked) <= 14 + 12, f"{net.waited:.0f} s of waiting and {len(net.asked)} requests"
    assert CS.queue() == [], "no session counts as a failed attempt"
    assert CS.next_due(CS.load_config()) <= datetime.now(cal.ET), "it does not count as a cycle that was done"
    kept = st.option_bar_index("SPY", provider="alpaca").height
    second, _ = run(lambda host, n: False, "alpaca", True, symbols=["SPY"], lookback_sessions=5)
    assert second["status"] in ("done", "partial") and CS.queue("pending") == []
    assert st.option_bar_index("SPY", provider="alpaca").height > kept


def test_when_only_the_price_source_is_silent_the_options_are_still_collected(cycle):
    run, CS, st = cycle
    rep, net = run(lambda host, n: "yahoo" in host, "alpaca", True, symbols=["SPY"])
    assert rep["status"] == "partial" and any("price bars" in e and "no answer" in e for e in rep["errors"])
    assert st.option_bar_index("SPY", provider="alpaca").height > 0 and CS.queue("pending") == [] and net.waited < 60


def test_when_only_the_option_source_is_silent_it_is_not_asked_once_per_session(cycle):
    run, CS, st = cycle
    rep, net = run(lambda host, n: "alpaca" in host, "alpaca", True, symbols=["SPY"], lookback_sessions=10)
    assert rep["status"] == "partial" and net.waited <= 60, f"{net.waited:.0f} s of waiting"
    assert len(CS.queue("pending")) == 10 and all(q["attempts"] == 1 for q in CS.queue()), "an outage of one source counts, as before"


def _chart_answer(self, client, sym, **p):
    """Yahoo's answer to the live check: three sessions of daily bars, or one bar for the shorter ones."""
    at = [int(datetime(2024, 3, d, 14, 30, tzinfo=timezone.utc).timestamp()) for d in (5, 6, 7)]
    return {"timestamp": at, "indicators": {"quote": [{k: [500.0] * 3 for k in ("open", "high", "low", "close")} | {"volume": [1] * 3}], "adjclose": [{"adjclose": [500.0] * 3}]}, "meta": {}}


def _card(source: str) -> dict:
    """What the page of sources is told about one of them."""
    from strata.data.providers import market as MK
    return next(r for r in MK.listing()["sources"] if r["id"] == source)["verification"]


def test_a_live_check_without_an_answer_keeps_the_last_good_one_and_names_both_days(tmp_settings, monkeypatch):  # noqa: F811
    from strata.data.providers import bench as B
    net = Internet(lambda host, n: True)
    monkeypatch.setattr(S, "_client", lambda: httpx.Client(transport=httpx.MockTransport(net)))
    monkeypatch.setattr(S.time, "sleep", lambda s: setattr(net, "waited", net.waited + s))
    first = B.benchmark_source("yahoo")  # nothing good is stored yet
    assert first["status"] == "failed" and first["reason"].startswith("Yahoo Finance did not answer on ") and "no internet connection" in first["reason"]
    assert "Error" not in json.dumps(first) and "Errno" not in json.dumps(first) and len(net.asked) <= 4 and net.waited <= 12, "one silent request is enough to know"
    with monkeypatch.context() as m:
        m.setattr(S.Yahoo, "_chart", _chart_answer)
        assert B.benchmark_source("yahoo")["status"] in ("verified", "partly verified")
    good = B.saved()["yahoo"]
    good["measured_at"] = "2026-03-02T17:00:00+00:00"
    B._save("yahoo", good)
    again = B.benchmark_source("yahoo")
    kept = B.saved()["yahoo"]
    assert again["status"] == "failed", "the check itself says what happened"
    assert kept["status"] == good["status"] and kept["measured_at"] == good["measured_at"] and kept["steps"] == good["steps"] and kept["last_try"]["measured_at"] == again["measured_at"]
    B.benchmark_source("yahoo")
    assert B.saved()["yahoo"]["steps"] == good["steps"] and "last_try" not in B.saved()["yahoo"]["last_try"]
    for res in ({**good, "label": "Yahoo options"}, {**again, "label": "Yahoo options"}):
        B._save("yahoo_options", res)
    card = _card("yahoo_options")
    assert card["status"] == good["status"] and card["checked_at"] == good["measured_at"]
    assert card["detail"].startswith("Yahoo options did not answer when it was checked again on ") and card["detail"].endswith("This is still the check of 2 March 2026.")


def test_the_guided_alpaca_check_without_an_answer_does_not_say_the_key_was_refused(tmp_settings, monkeypatch):  # noqa: F811
    from strata.data.providers import bench as B
    from strata.data.providers import market as MK
    monkeypatch.setattr(S.Alpaca, "available", lambda self: (True, ""))
    said = {"status": "failed", "verified": False, "measured_at": "2026-12-01T15:00:00+00:00", "steps": [{"ok": False, "error": "no answer"}]}
    monkeypatch.setattr(B, "benchmark_source", lambda *a, **k: {**said, "no_answer": True, "reason": "Alpaca did not answer on 1 December 2026. This computer may have no internet connection."})
    out = MK.alpaca_validation()
    assert out["summary"] == "Alpaca could not be reached, so the stored key was not checked." and "did not answer" in out["steps"][1]["detail"]
    assert "reject" not in json.dumps(out) and "not accepted" not in json.dumps(out)
    monkeypatch.setattr(B, "benchmark_source", lambda *a, **k: {**said, "steps": [{"ok": False, "error": "HTTP 401"}]})
    refused = MK.alpaca_validation()
    assert refused["summary"] == "The stored Alpaca credentials were not accepted." and "HTTP 401" in refused["steps"][1]["detail"]


def test_a_live_check_that_was_refused_replaces_the_good_one_and_says_when_it_last_worked(tmp_settings, monkeypatch):  # noqa: F811
    from strata.data.providers import bench as B

    def refused(self, client, sym, **p):
        raise S.SourceError("HTTP 403 from query1.finance.yahoo.com: no access")
    with monkeypatch.context() as m:
        m.setattr(S.Yahoo, "_chart", _chart_answer)
        B.benchmark_source("yahoo")
    good = {**B.saved()["yahoo"], "measured_at": "2026-03-02T17:00:00+00:00"}
    B._save("yahoo", good)
    monkeypatch.setattr(S.Yahoo, "_chart", refused)
    for _ in range(2):  # the second refusal still knows the good one
        B.benchmark_source("yahoo")
        now = B.saved()["yahoo"]
        assert now["status"] == "failed" and now["last_verified"] == good
        assert "failed: HTTP 403 from query1.finance.yahoo.com: no access" in now["reason"] and "The last check that worked was on 2 March 2026." in now["reason"]


@pytest.mark.parametrize("error", [httpx.ConnectError(NO_CONNECTION), httpx.ProxyError("403 Forbidden"), httpx.ReadTimeout("The read operation timed out")])
def test_databento_without_a_connection_says_so_in_a_sentence_and_keeps_the_last_quote(tmp_settings, monkeypatch, error):  # noqa: F811
    from strata.data.providers import databento as DB
    from strata.data.store import MarketStore

    def nobody(req):
        raise error
    monkeypatch.setattr(DB, "_key", lambda: "db-" + "x" * 29)
    monkeypatch.setattr(S, "_client", lambda: httpx.Client(transport=httpx.MockTransport(nobody)))
    rep = DB.access(MarketStore())
    assert rep["status"] == "failed" and rep["verified"] is False and rep["reason"].startswith("Databento could not be reached.")
    assert type(error).__name__ not in json.dumps(rep) and str(error) not in json.dumps(rep) and DB.saved()["status"] == "failed"
    path = tmp_settings / "access" / "databento.json"
    quoted = {"provider": "databento", "status": "quoted", "run_at": "2026-03-02T17:00:00+00:00", "verified": False, "spent_usd": 0.0, "stages": [{"stage": "quote", "ok": True, "detail": "the sample is priced at $0.0125"}]}
    path.write_text(json.dumps(quoted))
    for _ in range(2):
        DB.access(MarketStore())
        kept = DB.saved()
        assert kept["status"] == "quoted" and kept["run_at"] == quoted["run_at"] and [s["stage"] for s in kept["stages"]] == ["quote", "last try"]
        assert "could not be reached on " in kept["stages"][1]["detail"] and "still the check of 2 March 2026" in kept["stages"][1]["detail"]


# Where a module opens a connection. A new line here needs an entry in offline.ROUTES or offline.JOBS, or a call of
# offline.refuse where the owner asks for it, before the key is looked up.
CONNECTS = {"data/providers/sources.py", "data/providers/base.py", "data/providers/databento.py", "data/providers/access.py", "futures/providers.py", "ai/llm.py", "ai/toolchat.py"}


def test_the_modules_that_open_connections_are_the_known_ones():
    calls = {("httpx", a) for a in ("Client", "AsyncClient", "get", "post", "put", "request", "stream")} | {("anthropic", "Anthropic"), ("socket", "create_connection"), ("requests", "get"), ("requests", "post"),
                                                                                                          ("request", "urlopen"), ("client", "HTTPSConnection"), ("client", "HTTPConnection")}
    found = set()
    for p in PKG.rglob("*.py"):
        for n in ast.walk(ast.parse(p.read_text())):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name) and (n.func.value.id, n.func.attr) in calls:
                found.add(str(p.relative_to(PKG)))
    assert found <= CONNECTS, found - CONNECTS
