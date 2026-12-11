"""V13 fix (api-db-security-2): a run id is a name this server gave, never a path.

`DELETE /api/runs/%2e%2e` used to reach `run_dir("..")`, which is the data folder itself, and removed it with everything in it
(database, saved results, stored market history). The readers had the same hole: `/api/backtests/%2e%2e/trades` read
`<data>/trades.json`. A run id is now checked where it becomes a path, and a request with an id that cannot be one is a 404.
"""
from __future__ import annotations

import pytest

from tests.test_v2_research import tmp_settings  # noqa: F401  (fixture)


def _plant(data_dir):
    (data_dir / "market").mkdir(exist_ok=True)
    (data_dir / "market" / "keepsake.txt").write_text("stored market data")
    (data_dir / "trades.json").write_text('[{"id": 1, "secret": "outside results"}]')
    (data_dir / "results" / "aaaaaaaaaaaa").mkdir(parents=True, exist_ok=True)
    (data_dir / "results" / "aaaaaaaaaaaa" / "trades.json").write_text("[]")


@pytest.mark.parametrize("rid", ["%2e%2e", "%2E%2E", "%2e"])  # the client turns a bare "." or ".." into another path itself
def test_a_dot_segment_run_id_deletes_nothing(tmp_settings, rid):
    from fastapi.testclient import TestClient

    from strata.api.app import app
    _plant(tmp_settings)
    c = TestClient(app)
    r = c.delete(f"/api/runs/{rid}")
    assert r.status_code == 404, (rid, r.status_code, r.text)
    assert (tmp_settings / "market" / "keepsake.txt").read_text() == "stored market data"
    assert (tmp_settings / "app.db").exists() and (tmp_settings / "results" / "aaaaaaaaaaaa" / "trades.json").exists()


@pytest.mark.parametrize("path", ["/api/backtests/%2e%2e/trades", "/api/backtests/%2e%2e/trades.csv", "/api/backtests/%2e%2e/intraday",
                                  "/api/backtests/%2e%2e/trades/1"])
def test_a_dot_segment_run_id_reads_nothing_outside_results(tmp_settings, path):
    from fastapi.testclient import TestClient

    from strata.api.app import app
    _plant(tmp_settings)
    r = TestClient(app).get(path)
    assert r.status_code == 404, (path, r.status_code, r.text)
    assert "outside results" not in r.text


def test_run_dir_refuses_anything_that_is_not_a_plain_name(tmp_settings):
    from strata.api.results import InvalidRunId, delete_results, run_dir
    for bad in ("..", ".", "", "a/b", "../x", "/etc", "a\\b", "x" * 65, "a b", "a\x00b"):
        with pytest.raises(InvalidRunId):
            run_dir(bad)
        with pytest.raises(InvalidRunId):
            delete_results(bad)
    # ids this server makes (12 hex characters) and the older hand-made folder names still work
    for ok in ("0123456789ab", "t_auto", "t-stated", "A1"):
        assert run_dir(ok) == tmp_settings / "results" / ok


def test_an_ordinary_run_is_still_deleted(tmp_settings):
    from fastapi.testclient import TestClient

    from strata.api import db
    from strata.api.app import app
    rid = db.create_run("backtest", "x", {}, None, None, "h", {}, "1", False)
    d = tmp_settings / "results" / rid
    d.mkdir(parents=True)
    (d / "result.json").write_text("{}")
    assert TestClient(app).delete(f"/api/runs/{rid}").json() == {"ok": True}
    assert not d.exists() and db.get_run(rid) is None and (tmp_settings / "results").exists()
