"""V14: a library with an invented market, to try Strata out with on a Mac that holds no prices yet. It is made by one script in a folder of its own, and
as long as its mark lies in that folder every page, every table and every answer to an assistant says that the prices are invented."""
import subprocess
import sys
from pathlib import Path

import pytest

from strata.core import madeup
from tests.test_v14_results import _backtest_kit, _shown_from, library_routes, read_table

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "made_up_market.py"


def make(folder, *more):
    return subprocess.run([sys.executable, str(SCRIPT), str(folder), "--start", "2026-11-30", "--end", "2026-12-04", "--opt-from", "2026-12-03", *more],
                          capture_output=True, text=True, timeout=240)


@pytest.fixture(scope="module")
def library(tmp_path_factory):
    folder = tmp_path_factory.mktemp("tryout") / "Made-up market"
    r = make(folder)
    assert r.returncode == 0, r.stderr[-2000:]
    return folder


@pytest.fixture
def opened(library):
    from strata.config import get_settings, override_settings
    old = get_settings().data_dir
    override_settings(data_dir=library)
    yield library
    override_settings(data_dir=old)


def test_the_script_makes_a_marked_library_that_the_ready_questions_can_use(opened):
    from strata.data.store import MarketStore
    from strata.futures.store import FuturesStore
    from strata.plan import starters
    assert madeup.made_up() and "invented" in (opened / madeup.NAME).read_text()
    st = MarketStore(opened / "market")
    held = starters.stored(st)["symbols"]
    assert held["SPY"]["minutes"] == ["2026-11-30", "2026-12-04", 5] and held["SPY"]["options"] == ["2026-12-03", "2026-12-04", 2] and held["QQQ"]["minutes"][2] == 5
    assert (opened / "app.db").is_file()
    futures = FuturesStore(st).series()
    assert {(s["provider"], s["series_id"]) for s in futures} == {("import", "NQZ2026"), ("import", "ESZ2026")}, "invented bars are never shown under the name of a source"


def test_it_never_goes_into_a_folder_that_holds_something(library, tmp_path):
    before = sorted(p.name for p in library.iterdir())
    r = make(library)
    assert r.returncode != 0 and "is not empty" in r.stderr and sorted(p.name for p in library.iterdir()) == before
    (tmp_path / "notes.txt").write_text("mine")
    assert make(tmp_path).returncode != 0 and [p.name for p in tmp_path.iterdir()] == ["notes.txt"]


def test_the_pages_are_told_and_a_library_without_the_mark_says_nothing(library, tmp_path):
    from fastapi.testclient import TestClient

    from strata.api.app import app
    from strata.config import get_settings, override_settings
    old = get_settings().data_dir
    try:
        override_settings(data_dir=library)
        web = TestClient(app)
        assert web.get("/api/health").json()["made_up"] is True
        override_settings(data_dir=tmp_path)
        assert web.get("/api/health").json()["made_up"] is False
    finally:
        override_settings(data_dir=old)


def test_tables_descriptions_and_answers_to_an_assistant_carry_it(tmp_path, monkeypatch):
    tk, _, rid, _ = _backtest_kit(tmp_path)
    _shown_from(monkeypatch, tk)
    web = library_routes()
    plain = tk.call("get_result", {"result_id": rid})
    assert "made_up_market" not in plain and "prices" not in read_table(web.get(f"/api/lib/results/{rid}/trades.csv"))[0]
    monkeypatch.setattr(madeup, "made_up", lambda: True)
    marked = tk.call("get_result", {"result_id": rid})
    assert marked == {**plain, "made_up_market": madeup.SENTENCE}, "nothing else of the answer changes"
    head, rows = read_table(web.get(f"/api/lib/results/{rid}/trades.csv"))
    assert head[-2:] == ["prices", "result id"] and {r["prices"] for r in rows} == {"SYNTHETIC, not market prices"}
    assert "Its prices are SYNTHETIC, made up to try things out" in web.get(f"/api/lib/results/{rid}/about.txt").content.decode("utf-8-sig")
