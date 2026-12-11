"""V13 fixes (api-db-security-13, -14): wrong input is a 4xx with the reason, and an upload does not stay for ever.

-13: a configuration that did not validate (pydantic raised inside the handler), a run without its result file, a time that is
     not HH:MM, an upload whose meta is not JSON: each was a bare "500 Internal Server Error".
-14: every uploaded file stayed in cache/uploads, refused ones too, and the import job never removed it.
Synthetic input on throw-away folders.
"""
from __future__ import annotations

import pytest

from tests.helpers import chain, make_store, write_options  # noqa: F401
from tests.test_v2_research import tmp_settings  # noqa: F401  (fixture)


@pytest.fixture
def client(tmp_settings):
    from fastapi.testclient import TestClient

    from strata.api.app import app
    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.parametrize("method,path,body", [
    ("post", "/api/strategies", {"config": {"name": "x"}}),
    ("put", "/api/strategies/NOPE", {"config": {}}),
    ("post", "/api/portfolios", {"config": {"strategies": []}}),
    ("post", "/api/optimizations", {"config": {}}),
    ("post", "/api/research/entry-timing", {"config": {}, "path": "x", "times": []}),
])
def test_a_configuration_that_does_not_validate_is_a_422_with_the_reason(client, method, path, body):
    r = getattr(client, method)(path, json=body)
    assert r.status_code == 422, (path, r.status_code, r.text[:200])
    assert "validation error" in r.json()["detail"].lower()


def test_a_run_without_its_result_is_a_404(client):
    assert client.post("/api/backtests/NOPE/montecarlo", json={}).status_code == 404
    assert client.post("/api/optimizations/NOPE/apply", json={"index": 0}).status_code == 404


def test_an_optimisation_index_out_of_range_is_a_422(client, tmp_settings):
    (tmp_settings / "results" / "abcdefabcdef").mkdir(parents=True)
    (tmp_settings / "results" / "abcdefabcdef" / "optimization.json").write_text('{"configs": [{"params": {}}], "config": {"base": {}}}')
    assert client.post("/api/optimizations/abcdefabcdef/apply", json={"index": 5}).status_code == 422


def _uploads(tmp_settings):
    d = tmp_settings / "cache" / "uploads"
    return sorted(p.name for p in d.iterdir()) if d.exists() else []


def test_an_upload_with_meta_that_is_not_json_is_refused_and_leaves_nothing(client, tmp_settings):
    files = {"file": ("synthetic_upload.csv", b"date,name\n2024-01-02,SYNTHETIC\n", "text/csv")}
    r = client.post("/api/data/import", files=files, data={"kind": "events", "meta": "notjson"})
    assert r.status_code == 422 and "meta" in r.json()["detail"]
    assert _uploads(tmp_settings) == []


def test_an_upload_over_the_limit_is_refused_and_leaves_nothing(client, tmp_settings, monkeypatch):
    from strata.api import app as A
    monkeypatch.setattr(A, "MAX_UPLOAD_MB", 1)
    files = {"file": ("big.csv", b"x" * (2 * 2 ** 20), "text/csv")}
    r = client.post("/api/data/import", files=files, data={"kind": "events"})
    assert r.status_code == 413
    assert _uploads(tmp_settings) == []


@pytest.mark.parametrize("good", [True, False], ids=["import-succeeds", "import-fails"])
def test_the_import_job_removes_its_upload_when_it_ends(tmp_settings, good):
    from strata.api import tasks
    up = tmp_settings / "cache" / "uploads"
    up.mkdir(parents=True)
    f = up / "20261211000000_synthetic.csv"
    f.write_text("date,event_type,name\n2024-01-02,synthetic,SYNTHETIC EVENT\n" if good else "nothing,useful\n1,2\n")
    payload = {"path": str(f), "kind": "events", "symbol": None, "tz": "America/New_York", "meta": {}}
    if good:
        tasks.execute("r1", "import", payload, lambda *a: None, lambda: False)
    else:
        with pytest.raises(Exception):
            tasks.execute("r1", "import", payload, lambda *a: None, lambda: False)
    assert not f.exists()


def test_the_import_job_never_removes_a_file_outside_the_uploads_folder(tmp_settings):
    from strata.api import tasks
    f = tmp_settings / "mine.csv"
    f.write_text("nothing,useful\n1,2\n")
    with pytest.raises(Exception):
        tasks.execute("r1", "import", {"path": str(f), "kind": "events", "meta": {}}, lambda *a: None, lambda: False)
    assert f.exists()


def test_a_chain_time_that_is_not_hh_mm_is_a_422(client, tmp_settings):
    from datetime import date
    st = make_store(tmp_settings, "TST")
    write_options(st, "TST", date(2024, 3, 4), chain("10:00", {(100.0, "C"): (1.0, 1.2, 0.5)}, date(2024, 3, 8)))
    assert client.get("/api/data/chain/TST?time=bad").status_code == 422


# ----------------------------------------------------------------------------- api-db-security-15
@pytest.mark.parametrize("n,cap", [(275357, 4000), (10, 4000), (4001, 4000), (8000, 4000), (12345, 7)])
def test_the_intraday_curve_keeps_its_last_point_and_at_most_max_points(client, tmp_settings, n, cap):
    """A synthetic equity curve of n points; the route thins it for a chart."""
    import polars as pl
    d = tmp_settings / "results" / "abcdef012345"
    d.mkdir(parents=True)
    pl.DataFrame({"t": list(range(1_000_000, 1_000_000 + 60 * n, 60)), "equity": [100_000.0 + i for i in range(n)]}).write_parquet(d / "intraday.parquet")
    r = client.get(f"/api/backtests/abcdef012345/intraday?max_points={cap}").json()
    assert len(r["t"]) <= max(cap, 2) and len(r["t"]) == min(n, max(cap, 2))
    assert r["equity"][-1] == 100_000.0 + n - 1 and r["t"][-1] == 1_000_000 + 60 * (n - 1), "the final equity is served"
    assert r["equity"][0] == 100_000.0 and r["t"] == sorted(r["t"])
