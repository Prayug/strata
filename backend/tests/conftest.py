import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
# tests never touch the operating system's keychain: credentials go to a file in the temporary data directory
os.environ["STRATA_SECRET_STORE"] = "file"
os.environ.pop("STRATA_API_TOKEN", None)
os.environ["STRATA_OFFLINE"] = "1"  # the suite never downloads anything; sources are exercised through a mocked transport
from strata.core import offline as _offline  # noqa: E402

_offline.net()  # the application's own net: a test that forgets its stand-in is stopped before a packet leaves this computer (V14)
_offline.stand_ins = True  # the providers here are stand-ins, so the surfaces that ask them may be exercised (tests/test_v14_offline.py takes this back)

# Below that net stands a last line that does not use the code under test, because tests are also run on code that is broken, by
# accident or on purpose: a connection to another computer, and a real installer, downloader or Claude Code program, are refused in
# this process whatever the application does. (V14: a test once reached the update helper's installer on code without its guard, and
# pip changed the developer's own Python environment.) A stand-in program in a test's temporary folder is started as before.
STOPPED: list[str] = []
_STAND_INS = [os.path.realpath(p) + os.sep for p in (tempfile.gettempdir(), "/tmp")]  # and the folder of this run (below)
_REAL_PROGRAMS = frozenset({"pip", "pip3", "uv", "uvx", "brew", "curl", "wget", "npm", "npx", "pnpm", "yarn", "corepack", "claude"})


def _no_way_out(event, args, _stopped=STOPPED, _programs=_REAL_PROGRAMS, _own=_STAND_INS):
    what = None
    if event in ("socket.connect", "socket.sendto", "socket.sendmsg", "socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr", "socket.getnameinfo"):
        to = args[1] if event in ("socket.connect", "socket.sendto", "socket.sendmsg") and len(args) > 1 else args[0] if args else None
        host = to[0] if isinstance(to, tuple) and to else to if event.startswith("socket.get") else None
        host = host.decode("ascii", "replace") if isinstance(host, (bytes, bytearray)) else str(host or "")
        if host and host.lower().rstrip(".") not in ("localhost", "::1", "::", "0.0.0.0") and not host.startswith(("127.", "::ffff:127.")):
            what = f"a connection to {host}"
    elif event == "subprocess.Popen" and args:
        argv = [os.fsdecode(a) for a in ([args[1]] if isinstance(args[1], (str, bytes, os.PathLike)) else args[1] or [])]
        name = os.fsdecode(args[0] or (argv[0] if argv else ""))
        found = os.path.realpath(name if os.path.isabs(name) else shutil.which(name) or name)
        if (os.path.basename(name) in _programs and not found.startswith(tuple(_own))) or argv[1:3] == ["-m", "pip"]:
            what = "a real program: " + " ".join(argv[:5])
    if what:
        _stopped.append(what)
        raise AssertionError(f"stopped by the tests' own block, below the application: {what}")


if os.environ.get("STRATA_LIVE") != "1":  # tests/test_live.py asks the real providers, when it is told to
    sys.addaudithook(_no_way_out)
# every test has its own temporary data directory: the one-machine-at-a-time lease (strata.core.instance) is switched
# off here so that hundreds of directories do not each get a heartbeat thread. test_v6_instance.py switches it on.
os.environ["STRATA_INSTANCE_GUARD"] = "0"
os.environ.pop("STRATA_INSTANCE_KERNEL", None)
# No test reads or writes the user's own data folder by accident. A test that does not point the application at a folder of
# its own used to get the repository's data/: the provider tests recorded their mocked calls in the real application database
# (604 rows of `llm_usage` with model names like "gpt-x" were found there), and any test that opened that database touched
# the folder. The default is now a throw-away folder for the whole run; a test that needs the real market data names it
# explicitly and reads it (tests/test_v11_audit_levels.py), and `tests/test_data_folder_guard.py` holds the rule.
REAL_DATA_DIR = Path(__file__).resolve().parents[2] / "data"
if not os.environ.get("STRATA_DATA_DIR") or Path(os.environ["STRATA_DATA_DIR"]).expanduser().resolve() == REAL_DATA_DIR.resolve():
    import atexit
    SESSION_DATA_DIR = tempfile.mkdtemp(prefix="strata-tests-")
    os.environ["STRATA_DATA_DIR"] = SESSION_DATA_DIR
    atexit.register(shutil.rmtree, SESSION_DATA_DIR, ignore_errors=True)


@pytest.fixture(autouse=True)
def _never_the_real_credential_store(monkeypatch):
    """Before EVERY test: credentials go to a file in the test's data folder, and the operating system's keychain cannot be
    reached. The switch is set again each time because one test changing the process's environment once sent every later
    test that saved a key to the real macOS Keychain (see tests/test_v11_worker.py). And should a test still end up on the
    keychain backend without stubbing it, the command itself is refused here, loudly, instead of run."""
    os.environ["STRATA_SECRET_STORE"] = "file"
    from strata.api import settings
    real = settings._run

    def guarded(cmd, *a, **k):
        if cmd and str(cmd[0]).rsplit("/", 1)[-1] in ("security", "secret-tool"):
            raise AssertionError(f"a test reached for the operating system's credential store ({cmd[0]} {cmd[1] if len(cmd) > 1 else ''}); "
                                 "tests keep credentials in a file (STRATA_SECRET_STORE=file) or stub settings._run")
        return real(cmd, *a, **k)
    monkeypatch.setattr(settings, "_run", guarded)
    yield
    os.environ["STRATA_SECRET_STORE"] = "file"


@pytest.fixture(autouse=True, scope="session")
def _stand_ins_live_in_the_folder_of_this_run(tmp_path_factory):
    _STAND_INS.append(str(tmp_path_factory.getbasetemp().resolve()) + os.sep)


@pytest.fixture(autouse=True)
def _nothing_got_past_the_application():
    """What only the last line above stopped is a failed test, also when the code under test swallowed the refusal."""
    from strata.core import instance
    STOPPED.clear()
    instance.DEFAULT_WAIT = 0.0  # a command that a test ran in this process leaves its own behind: it waits 25 seconds for a folder in use
    yield
    instance.closed()  # a server's data folder is one test's
    assert STOPPED == [], "stopped by the tests' own block, below the application: " + "; ".join(STOPPED)


@pytest.fixture(autouse=True)
def _clean_secret_cache():
    from strata.api import settings
    settings._cache.clear()
    yield
    settings._cache.clear()


@pytest.fixture(autouse=True, scope="session")
def _known_time_zone():
    """The tests written before V10 are those of a user whose time zone is known (the setting they were written under: a time
    with no zone is read in the zone of Settings, and said). V10 asks about such a time until the zone is known; the V10
    tests switch this off where that question is what they test."""
    from strata.api import settings
    old = settings.DEFAULTS.get("ui.timezone_confirmed")
    settings.DEFAULTS["ui.timezone_confirmed"] = True
    # the same for V10's go-ahead before a reading with several parts runs: the earlier tests post such a request and look
    # at what ran. test_v10.py switches it on where the waiting is what is tested.
    old_c = settings.DEFAULTS.get("ai.confirm_complex")
    settings.DEFAULTS["ai.confirm_complex"] = False
    # V11: a hosted model is only called under a spending limit the user has set. The tests written before it call the
    # hosted adapters through a mocked transport; test_v11_toolagent.py sets the limit to zero where the refusal is what is tested.
    old_s = settings.DEFAULTS.get("llm.spend_limit_usd")
    settings.DEFAULTS["llm.spend_limit_usd"] = 1000
    yield
    settings.DEFAULTS["ui.timezone_confirmed"] = old
    settings.DEFAULTS["ai.confirm_complex"] = old_c
    settings.DEFAULTS["llm.spend_limit_usd"] = old_s


@pytest.fixture(autouse=True)
def _a_server_that_is_not_stopping():
    """"The server is stopping" is one flag for the whole process, and it is set whenever a test closes the application (a
    TestClient leaving its lifespan). A test that then starts an answer is told "Strata is restarting". Every test begins
    with the flag cleared, whatever ran before it."""
    from strata.api import shutdown
    shutdown._stopping.clear()
    yield


@pytest.fixture(autouse=True)
def _fresh_reference_and_plan_caches():
    """Each test reads its own small store. The independent reference keeps one in-memory copy of the last store it loaded,
    and the plan calculators keep the tables of the instruments they have read; left over from another test's store, either
    one makes a check compare against the wrong data. Since V11 a disagreement withholds the answer, so a stale copy no
    longer just prints a wrong check line: it changes what the test sees."""
    def clear():
        try:
            from strata.research import reference as RF
            RF._REF = None
        except Exception:
            pass
        for name in ("strata.plan.study", "strata.plan.recheck"):
            mod = __import__("sys").modules.get(name)
            if mod is not None and hasattr(mod, "clear_cache"):
                mod.clear_cache()
    clear()
    yield
    clear()
