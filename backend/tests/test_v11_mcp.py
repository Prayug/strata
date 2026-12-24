"""V11: Strata as a local MCP server, used the way an assistant uses it: a child process on standard input and output,
driven by the SDK's own client. Skipped when the `mcp` package is not installed (it is an optional dependency)."""
from __future__ import annotations

import json
import os
import subprocess
import sys

import anyio
import pytest

pytest.importorskip("mcp")
from mcp import Client, StdioServerParameters  # noqa: E402

from strata.plan import toolkit as T  # noqa: E402
from tests import v11_fixture as F  # noqa: E402

PLANTED = "sk-planted-credential-that-must-never-leave"
SECRETS = {"ANTHROPIC_API_KEY": PLANTED, "POLYGON_API_KEY": PLANTED, "DATABENTO_API_KEY": PLANTED, "OPENAI_API_KEY": PLANTED, "SOME_TOKEN": PLANTED}


def params(data_dir, *extra: str) -> StdioServerParameters:
    env = {**os.environ, **SECRETS, "STRATA_DATA_DIR": str(data_dir)}
    return StdioServerParameters(command=sys.executable, args=["-m", "strata.mcp_server", *extra], env=env, cwd=os.path.dirname(os.path.dirname(__file__)))


def text(result) -> str:
    return "".join(getattr(c, "text", "") for c in result.content)


def test_an_assistant_can_discover_the_tools_run_a_study_and_inspect_it(tmp_path):
    F.build(tmp_path)
    (tmp_path / ".env").write_text(f"ORATS_API_KEY={PLANTED}\n")
    seen: list[str] = []

    async def session():
        async with Client(params(tmp_path)) as c:
            assert c.server_info.name == "strata" and c.instructions == T.INSTRUCTIONS
            listed = (await c.list_tools()).tools
            assert [t.name for t in listed] == [t["name"] for t in T.TOOLS]
            by = {t.name: t for t in listed}
            assert all(t.annotations.destructive_hint is False and t.annotations.open_world_hint is False for t in listed)
            # they store their own results (V12: run_backtests too)
            assert {n for n, t in by.items() if not t.annotations.read_only_hint} == {"run_study", "run_backtest", "run_backtests", "lab"}  # V13: the lab writes its registry
            assert by["run_study"].input_schema["required"] == ["plan"] and len(by["run_study"].description) > 100

            async def call(name, args):
                r = await c.call_tool(name, args)
                seen.append(text(r))
                return r

            d = await call("describe_data", {})
            assert not d.is_error and [i["symbol"] for i in d.structured_content["instruments"]] == ["SPY"]
            g = await call("plan_guide", {"topic": "study"})
            assert not g.is_error and text(g).lstrip().startswith("HOW TO") and "\\n" not in text(g)[:400]  # plain text, not JSON
            chk = await call("check_plan", {"plan": F.NOON})
            assert chk.structured_content["valid"] is True and "12:01" in chk.structured_content["reading"]
            run = await call("run_study", {"plan": F.NOON, "question": "down at noon, green close?"})
            out = run.structured_content
            assert not run.is_error and out["status"] == "confirmed" and "7 of 14" in out["headline"] and json.loads(text(run)) == out
            rows = await call("get_rows", {"result_id": out["result_id"], "which": "hits"})
            assert rows.structured_content["total"] == 7
            chart = await call("chart_data", {"result_id": out["result_id"]})
            assert chart.structured_content["chart"] == "bars"
            bad = await call("run_study", {"plan": {**F.UP_DAY, "measure": {"type": "average", "value": "close"}}})
            assert bad.is_error and "statistics" in bad.structured_content["error"]["problems"][0]["message"]
            nope = await call("run_study", {"plan": {**F.UP_DAY, "symbol": "TSLA"}})
            assert nope.is_error and "not stored" in text(nope)
            gone = await call("get_result", {"result_id": "../../../etc/passwd"})
            assert gone.is_error and gone.structured_content["error"]["kind"] == "not_found"
            two = [None, None]

            async def one(i):
                two[i] = await call("run_study", {"plan": {**F.UP_DAY, "assumptions": [f"run {i}"]}})
            async with anyio.create_task_group() as tg:  # two calculations at once: the server keeps answering
                tg.start_soon(one, 0)
                tg.start_soon(one, 1)
            assert all(not r.is_error and "20 of 40" in r.structured_content["headline"] for r in two)
    anyio.run(session)
    assert seen and not any(PLANTED in s or name in s for s in seen for name in SECRETS)
    made = sorted(p.name for p in (tmp_path / "plan_results").iterdir())
    assert len(made) == 6 and all(len(n.split(".")[0]) == 12 for n in made)  # three results, two files each, nothing else
    assert sorted(p.name for p in tmp_path.iterdir() if p.name not in ("market", "plan_results", "work")) == [".env"]  # no database, no cache, no lock made
    assert all(p.name[0] == "w" and p.suffix == ".json" for p in (tmp_path / "work").iterdir())  # V14: what is running, one small file each, for the application's Stop


def test_the_time_limit_of_a_calculation_reaches_the_assistant_as_a_reason(tmp_path):
    F.build(tmp_path)

    async def session():
        async with Client(params(tmp_path, "--study-seconds", "0.01", "--workers", "1")) as c:
            r = await c.call_tool("run_study", {"plan": F.NOON})
            assert r.is_error and r.structured_content["error"]["kind"] == "timeout" and "stopped after" in text(r)
            d = await c.call_tool("describe_data", {})  # the server itself is unharmed
            assert not d.is_error
    anyio.run(session)
    assert not (tmp_path / "plan_results").exists()


def test_the_server_refuses_a_folder_that_is_not_a_strata_store_and_creates_nothing(tmp_path):
    env = {**os.environ, "STRATA_DATA_DIR": str(tmp_path / "nowhere")}
    r = subprocess.run([sys.executable, "-m", "strata.mcp_server"], env=env, input="", capture_output=True, text=True, timeout=60,
                       cwd=os.path.dirname(os.path.dirname(__file__)))
    assert r.returncode != 0 and "is not a Strata data folder" in r.stderr and r.stdout == ""
    assert not (tmp_path / "nowhere").exists()


def test_results_can_be_kept_outside_the_data_folder(tmp_path):
    F.build(tmp_path / "data")
    out = tmp_path / "elsewhere"

    async def session():
        async with Client(params(tmp_path / "data", "--results-dir", str(out))) as c:
            r = await c.call_tool("run_study", {"plan": F.UP_DAY})
            assert not r.is_error
    anyio.run(session)
    assert len(list(out.iterdir())) == 2 and not (tmp_path / "data" / "plan_results").exists()


def test_at_the_size_limit_of_the_results_folder_a_run_is_refused_and_stored_results_stay_readable(tmp_path):
    F.build(tmp_path)

    async def session():
        async with Client(params(tmp_path, "--results-mb", "0.001")) as c:  # 1,049 bytes: one result fills it
            first = await c.call_tool("run_study", {"plan": F.UP_DAY})
            assert not first.is_error
            rid = first.structured_content["result_id"]
            r = await c.call_tool("run_study", {"plan": F.NOON})
            err = r.structured_content["error"]
            # 0.001 MB is 1,048.576 bytes: a folder of 1,049 bytes or more is at the limit, and that is the number said
            assert r.is_error and err["kind"] == "limit" and "its limit is 0.001 MB (1,049 bytes; here 1 MB is 1,048,576 bytes)" in err["message"]
            assert "never deletes a result" in err["message"] and str(tmp_path) not in err["message"]
            got = await c.call_tool("get_result", {"result_id": rid})
            assert not got.is_error and got.structured_content["headline"] == first.structured_content["headline"]
            d = await c.call_tool("describe_data", {})
            assert d.structured_content["limits"]["stored_results"].startswith("at most 0.001 MB")
    anyio.run(session)
    assert len(list((tmp_path / "plan_results").iterdir())) == 2  # the first result's two files, nothing more, nothing removed


@pytest.mark.parametrize("value", ["inf", "nan", "0", "-1"])
def test_the_results_limit_must_be_a_finite_number_above_0(value):
    from strata import mcp_server
    with pytest.raises(SystemExit) as e:
        mcp_server._parse(["--results-mb", value])
    assert e.value.code == 2
    assert mcp_server._parse(["--results-mb", "1e6"]).results_mb == 1e6
