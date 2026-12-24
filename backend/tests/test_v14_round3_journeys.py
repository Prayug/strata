"""V14, third round: the findings of the walk through the product as an owner uses it. Imports of the Data page first."""
from __future__ import annotations

import json
from datetime import date, timedelta
from types import SimpleNamespace

import polars as pl
import pytest

from strata.core import calendar as cal
from strata.data.importers import import_file, look
from strata.data.store import MarketStore


def _store(tmp_path) -> MarketStore:
    return MarketStore(tmp_path / "market")


def _daily(days, fmt="%m/%d/%Y", close=lambda i: 100 + i, tail="") -> str:
    return "Date,Open,High,Low,Close,Volume\n" + "".join(f"{d.strftime(fmt)},{close(i)},{close(i) + 1},{close(i) - 1},{close(i) + .5},1000\n" for i, d in enumerate(days)) + tail


# ----------------------------------------------------------------------------- 1, 2: which way round the dates are, and what is stored of them
def test_dates_written_month_first_are_told_by_the_whole_column(tmp_path):
    days = cal.trading_days(date(2026, 1, 2), date(2026, 1, 30))
    f = tmp_path / "us.csv"
    f.write_text(_daily(days))
    st = _store(tmp_path)
    rep = import_file(str(f), "underlying_daily", "TST", store=st)
    assert st.read_daily("TST")["date"].to_list() == days and rep["first"] == "2026-01-02" and rep["last"] == "2026-01-30" and rep["rows"] == len(days)
    # the same days written the European way are the same days
    g = tmp_path / "eu.csv"
    g.write_text(_daily(days, "%d/%m/%Y"))
    import_file(str(g), "underlying_daily", "TSU", store=st)
    assert st.read_daily("TSU")["date"].to_list() == days


def test_days_up_to_the_twelfth_are_told_by_the_days_the_market_was_open(tmp_path):
    days = cal.trading_days(date(2025, 3, 3), date(2025, 3, 12))
    f = tmp_path / "us.csv"
    f.write_text(_daily(days))
    st = _store(tmp_path)
    got = look(str(f), "underlying_daily", "TST", store=st)
    assert got["ask"] is None and (got["first"], got["last"]) == ("2025-03-03", "2025-03-12") and "month first" in " ".join(got["notes"])
    assert not st.has_daily("TST"), "looking at a file stores nothing"


def test_dates_nothing_decides_are_asked_and_never_guessed(tmp_path):
    f = tmp_path / "one.csv"
    f.write_text("Date,Open,High,Low,Close\n01/05/2026,100,101,99,100.5\n")            # Monday 5 January, or Friday 1 May
    st = _store(tmp_path)
    got = look(str(f), "underlying_daily", "TST", store=st)
    assert got["ask"]["open"] and got["ask"]["example"] == "01/05/2026"
    assert got["ask"]["readings"]["mdy"]["example"] == "5 January 2026" and got["ask"]["readings"]["dmy"]["example"] == "1 May 2026"
    with pytest.raises(ValueError, match="5 January 2026 or 1 May 2026"):
        import_file(str(f), "underlying_daily", "TST", store=st)
    assert not st.has_daily("TST")
    import_file(str(f), "underlying_daily", "TST", store=st, order="mdy")
    assert st.read_daily("TST")["date"].to_list() == [date(2026, 1, 5)]


def test_options_whose_days_have_two_readings_are_asked_too(tmp_path):
    rows = "".join(f"01/05/2026 10:00,01/16/2026,{k},{r},1.0,1.1\n" for k in (680, 685) for r in "CP")
    f = tmp_path / "opt.csv"
    f.write_text("ts,expiration,strike,right,bid,ask\n" + rows)
    st = _store(tmp_path)                                      # the expirations decide: there is no sixteenth month
    import_file(str(f), "option_quotes", "TST", store=st)
    assert st.option_days("TST", "quote", "import") == [date(2026, 1, 5)]
    g = tmp_path / "opt2.csv"
    g.write_text("ts,expiration,strike,right,bid,ask\n" + rows.replace("01/16/2026", "02/06/2026"))
    assert look(str(g), "option_quotes", "TST", store=st)["ask"]["open"]


def test_an_event_keeps_its_time_and_a_split_its_day(tmp_path):
    f = tmp_path / "ev.csv"
    f.write_text("date,event_type,time,description\n01/28/2026,FOMC,14:00,Rate decision\n02/11/2026,CPI,8:30,Inflation\n")
    st = _store(tmp_path)
    import_file(str(f), "events", None, store=st)
    ev = st.read_events().sort("date")
    assert ev["date"].to_list() == [date(2026, 1, 28), date(2026, 2, 11)] and ev["time"].to_list() == ["14:00", "08:30"]
    g = tmp_path / "split.csv"
    g.write_text("ex_date,action,ratio,amount\n06/10/2024,split,10,\n03/28/2024,dividend,,0.25\n")
    import_file(str(g), "corporate_actions", "TST", store=st)
    a = st.read_corporate_actions("TST").sort("ex_date")
    assert a["ex_date"].to_list() == [date(2024, 3, 28), date(2024, 6, 10)] and a["ratio"].to_list() == [None, 10.0]
    g.write_text("ex_date,action,ratio,amount\n2024-06-28,dividend,,0.30\n2024-06-10,split,4,\n")            # one more, and one that is stored: the others stay
    import_file(str(g), "corporate_actions", "TST", store=st)
    assert st.read_corporate_actions("TST").sort("ex_date").select("ex_date", "ratio", "amount").rows() == [(date(2024, 3, 28), None, .25), (date(2024, 6, 10), 4.0, None), (date(2024, 6, 28), None, .3)]


# ----------------------------------------------------------------------------- 3: rows that cannot be right
def test_rows_that_cannot_be_right_are_left_out_and_counted_by_reason(tmp_path):
    f = tmp_path / "odd.csv"
    f.write_text("Date,Open,High,Low,Close,Volume\n"
                 "2025-03-03,100,101,99,100.5,10\n2025-03-04,-5,101,99,100.5,10\n2025-03-05,100,98,99,98.5,10\n2025-03-06,100,101,99,150,10\n"
                 "2025-03-07,100,101,99,,10\n2025-03-08,100,101,99,100.5,10\n2025-03-10,100,101,99,100.5,10\n2025-03-10,100,101,99,100.7,10\n,,,,,\n")
    st = _store(tmp_path)
    rep = import_file(str(f), "underlying_daily", "TST", store=st)
    assert st.read_daily("TST")["date"].to_list() == [date(2025, 3, 3), date(2025, 3, 10)] and st.read_daily("TST")["close"].to_list() == [100.5, 100.7]
    assert rep["input_rows"] == 9 and rep["rows"] == 2 and sum(rep["left_out"].values()) == 7
    words = rep["left_out"]
    assert {k: v for k, v in words.items() if "zero or below" in k} and any("high is below the low" in k and v == 2 for k, v in words.items())
    assert any("market was closed" in k and v == 1 for k, v in words.items()) and any("date is given twice" in k for k in words) and words["no date is given"] == 1
    json.dumps(rep)


def test_marks_of_thousands_are_read_and_a_crossed_row_is_counted(tmp_path):
    f = tmp_path / "th.csv"
    f.write_text('Date,Open,High,Low,Close\n2025-03-03,"1,100.50","1,101.00","1,099.00","1,100.75"\n2025-03-04,999.5,"1,000.00",998,999.75\n')
    st = _store(tmp_path)
    import_file(str(f), "underlying_daily", "TST", store=st)
    assert st.read_daily("TST")["close"].to_list() == [1100.75, 999.75]
    g = tmp_path / "opt.csv"
    g.write_text("ts,expiration,strike,right,bid,ask\n2025-03-03 10:00,2025-03-21,100,C,1.0,1.1\n2025-03-03 10:00,2025-03-21,105,C,1.5,1.1\n")
    rep = import_file(str(g), "option_quotes", "TST", store=st)
    assert rep["rows"] == 1 and rep["rejected"] == 1 and any("below the bid" in k for k in rep["left_out"])
    json.dumps(rep)                                             # the report of a job is stored as JSON: a time in it stopped the whole import


def test_a_file_that_cannot_be_read_is_refused_in_words(tmp_path):
    st = _store(tmp_path)
    (tmp_path / "empty.csv").write_text("")
    with pytest.raises(ValueError, match="empty"):
        import_file(str(tmp_path / "empty.csv"), "underlying_daily", "TST", store=st)
    (tmp_path / "wrong.csv").write_text("name,comment\na,b\n")
    with pytest.raises(ValueError, match="no column for date, open, high, low, close"):
        import_file(str(tmp_path / "wrong.csv"), "underlying_daily", "TST", store=st)
    (tmp_path / "f.csv").write_text(_daily(cal.trading_days(date(2025, 3, 3), date(2025, 3, 20))))
    with pytest.raises(ValueError, match="write the symbol"):
        import_file(str(tmp_path / "f.csv"), "underlying_daily", None, store=st)
    with pytest.raises(ValueError, match="Daily prices"):
        import_file(str(tmp_path / "f.csv"), "underlying_minutes", "TST", store=st)


def test_a_stored_row_without_a_date_is_no_day_and_the_library_opens(tmp_path):
    from strata.data.catalog import symbol_coverage
    from strata.data.readiness import readiness
    st = _store(tmp_path)
    days = cal.trading_days(date(2025, 3, 3), date(2025, 3, 31))
    (tmp_path / "f.csv").write_text(_daily(days))
    import_file(str(tmp_path / "f.csv"), "underlying_daily", "TST", store=st)
    p = next(st.root.rglob("daily.parquet"))
    df = pl.read_parquet(p)
    pl.concat([df, df.head(1).with_columns(pl.lit(None, dtype=pl.Date).alias("date"))]).write_parquet(p)      # as V14 before this stored it
    st = _store(tmp_path)
    assert st.read_daily("TST")["date"].to_list() == days
    cov = symbol_coverage(st, "TST")
    assert cov["daily"]["sessions"] == len(days) and cov["datasets"][0]["rows"] == len(days)
    readiness(st)


def test_days_the_market_was_closed_that_an_earlier_import_stored_are_said(tmp_path):
    from strata.data.catalog import symbol_coverage
    st = _store(tmp_path)
    days = cal.trading_days(date(2026, 1, 2), date(2026, 1, 12))
    wrong = [date(d.year, d.day, d.month) for d in days]                                     # as the days were stored before: day and month exchanged
    st.write_daily("TST", pl.DataFrame({"date": wrong, "open": [1.0] * len(wrong), "high": [2.0] * len(wrong), "low": [.5] * len(wrong), "close": [1.0] * len(wrong), "volume": [1.0] * len(wrong)}), provider="import")
    cov = symbol_coverage(st, "TST")
    assert cov["daily"]["closed_days"] == sum(not cal.is_trading_day(d) for d in wrong) > 0
    # importing the file again in the place of what was imported before leaves only the days of the file
    (tmp_path / "f.csv").write_text(_daily(days))
    got = look(str(tmp_path / "f.csv"), "underlying_daily", "TST", store=st, order="mdy")
    assert got["stored_before"]["days"] == len(wrong) and got["stored_before"]["closed"] > 0
    import_file(str(tmp_path / "f.csv"), "underlying_daily", "TST", store=st, order="mdy", meta={"fresh": True})
    assert st.read_daily("TST")["date"].to_list() == days and "closed_days" not in symbol_coverage(st, "TST")["daily"]


# ----------------------------------------------------------------------------- the form for folders and archives
def _minutes(days, fmt="%m/%d/%Y", sep=",", names=True) -> str:
    out = sep.join(["Date", "Time", "Open", "High", "Low", "Close", "Volume"]) + "\n" if names else ""
    for d in days:
        o = cal.session_bounds(d)[0]
        for i in range(cal.session_minutes(d)):
            out += sep.join([d.strftime(fmt), (o + timedelta(minutes=i)).strftime("%H:%M"), "100", "101", "99", "100.5", "10"]) + "\n"
    return out


def test_a_folder_is_read_first_and_stored_as_it_was_read(tmp_path):
    from strata.data import bulk
    folder = tmp_path / "files"
    folder.mkdir()
    days = cal.trading_days(date(2026, 1, 5), date(2026, 1, 9)) + cal.trading_days(date(2026, 1, 20), date(2026, 1, 21))
    (folder / "a.csv").write_text(_minutes(days[:5]) + "01/06/2026,08:00,100,101,99,100.5,10\n01/06/2026,10:00,100,90,99,95,10\n")      # its days alone could be read two ways
    (folder / "b.csv").write_text(_minutes(days[5:]))                                                                                 # the other file tells
    (folder / "empty.csv").write_text("")
    (folder / "notes.csv").write_text("name,comment\na,b\n")
    st = _store(tmp_path)
    info = bulk.inspect(str(folder))
    assert len(info["files"]) == 2 and {u["path"].rsplit("/", 1)[1]: u["why"] for u in info["unrecognised"]} == {"empty.csv": "the file is empty", "notes.csv": None}
    dry = bulk.import_path(str(folder), symbol="TST", store=st, dry=True)
    assert dry["ask"] is None and (dry["first"], dry["last"], dry["days"]) == ("2026-01-05", "2026-01-21", 7) and dry["rows_written"] == 7 * 390
    assert sorted(dry["rejected"].values()) == [1, 1] and not st.stored_symbols(), "a dry run stores nothing"
    rep = bulk.import_path(str(folder), symbol="TST", store=st, fmt={"layout": None})
    assert {k: rep[k] for k in ("first", "last", "days", "rows_written", "rejected", "skipped")} == {k: dry[k] for k in ("first", "last", "days", "rows_written", "rejected", "skipped")}
    assert sorted(st.read_bars("TST", "1m")["ts"].dt.convert_time_zone("America/New_York").dt.date().unique().to_list()) == days


def test_a_folder_whose_dates_nothing_decides_is_asked_about(tmp_path):
    from strata.data import bulk
    f = tmp_path / "one.csv"
    f.write_text("Date;Open;High;Low;Close\n01/05/2026;1.100,50;1.101,00;1.099,00;1.100,75\n")
    st = _store(tmp_path)
    ask = bulk.import_path(str(f), symbol="TST", store=st, fmt={"layout": None, "dry": True})["ask"]
    assert ask["open"] and ask["readings"]["mdy"]["example"] == "5 January 2026"
    with pytest.raises(ValueError, match="two ways"):
        bulk.import_path(str(f), symbol="TST", store=st)
    bulk.import_path(str(f), symbol="TST", store=st, fmt={"layout": None, "order": "dmy"})
    assert st.read_daily("TST").select("date", "close").rows() == [(date(2026, 5, 1), 1100.75)]
    with pytest.raises(ValueError, match="does not say whose prices"):
        bulk.import_path(str(f), store=st, fmt={"layout": None, "order": "dmy", "dry": True})


def test_a_day_with_its_name_of_the_month_and_quotes_with_a_time_column(tmp_path):
    from strata.data import bulk
    f = tmp_path / "names.csv"
    f.write_text('Date,Open,High,Low,Close\n"Jan 5, 2026",100,101,99,100.5\n"Jan 12, 2026",100,101,99,100.5\n')
    st = _store(tmp_path)
    bulk.import_path(str(f), symbol="TST", store=st)
    assert st.read_daily("TST")["date"].to_list() == [date(2026, 1, 5), date(2026, 1, 12)]
    g = tmp_path / "quotes.csv"
    g.write_text("quote_date,quote_time,expiration,strike,option_type,bid,ask\n" + "".join(f"01/20/2026,10:0{i},02/06/2026,{k},{r},1.0,1.1\n" for i in range(3) for k in (100, 105) for r in ("Call", "Put")))
    rep = bulk.import_path(str(g), symbol="TST", store=st)
    q = st.read_option_day("TST", date(2026, 1, 20))
    assert rep["rows_written"] == 12 and q["expiration"].unique().to_list() == [date(2026, 2, 6)] and q["ts"].n_unique() == 3


# ----------------------------------------------------------------------------- the two steps of the page
from tests.test_v2_research import tmp_settings  # noqa: E402,F401  (fixture)


@pytest.fixture
def client(tmp_settings, monkeypatch):  # noqa: F811
    from fastapi.testclient import TestClient

    from strata.api import app as appmod
    ran: list[tuple] = []
    monkeypatch.setattr(appmod, "jobs", SimpleNamespace(submit=lambda rid, kind, payload: ran.append((kind, payload))))
    c = TestClient(appmod.app, raise_server_exceptions=False)
    c.ran = ran
    return c


def run_kind(kind: str, payload: dict) -> dict:
    """What a job does with it."""
    from strata.api.tasks import execute
    return execute("r1", kind, payload, lambda *_: None, lambda: False)


def _send(client, text: str, **form):
    return client.post("/api/data/import/read", files={"file": ("my.csv", text.encode(), "text/csv")}, data={"kind": "underlying_daily", "symbol": "TST", **form})


def test_the_page_reads_first_asks_what_it_cannot_tell_and_stores_what_it_showed(client):
    from strata.config import get_settings
    up = get_settings().cache_dir / "uploads"
    two = "Date,Open,High,Low,Close\n01/05/2026,100,101,99,100.5\n"
    r = _send(client, two)
    assert r.status_code == 200 and r.json()["ask"]["open"] and r.json()["token"] is None and not list(up.glob("read-*")), "a file that waits for an answer is not kept"
    r = _send(client, two, order="mdy").json()
    assert (r["first"], r["rows"], r["ask"]) == ("2026-01-05", 1, None) and not client.ran and not MarketStore().has_daily("TST")
    assert client.post("/api/data/import/store", json={"token": "../../x"}).status_code == 404
    assert client.post("/api/data/import/store", json={"token": r["token"]}).status_code == 200
    assert client.post("/api/data/import/store", json={"token": r["token"]}).status_code == 404, "it is stored once"
    kind, payload = client.ran[0]
    out = run_kind(kind, payload)
    assert out["rows"] == 1 and MarketStore().read_daily("TST")["date"].to_list() == [date(2026, 1, 5)] and not list(up.glob("read-*"))


@pytest.mark.parametrize("text,form,words", [
    ("", {}, "the file is empty"), ("name,comment\na,b\n", {}, "has no column for"), ("Date,Open,High,Low,Close\n2025-03-03,1,1,1,1\n", {"symbol": ""}, "write the symbol"),
    ("Date,Open,High,Low,Close\n2026-13-45,1,1,1,1\n", {}, "cannot read the time")])
def test_a_file_that_is_refused_is_refused_in_words(client, text, form, words):
    r = _send(client, text, **form)
    assert r.status_code == 422 and words in r.json()["detail"] and "Error" not in r.json()["detail"], r.text


def test_a_folder_is_read_by_a_job_that_stores_nothing(client, tmp_path):
    f = tmp_path / "in" / "one.csv"
    f.parent.mkdir()
    f.write_text(_daily(cal.trading_days(date(2025, 3, 3), date(2025, 3, 12))))
    assert client.post("/api/data/import/bulk", json={"path": str(f), "symbol": "TST", "dry": True}).status_code == 200
    out = run_kind(*client.ran[0])
    assert out["dry"] and out["first"] == "2025-03-03" and not MarketStore().stored_symbols()
    client.post("/api/data/import/bulk", json={"path": str(f), "symbol": "TST"})
    assert run_kind(*client.ran[1])["rows_written"] == 8 and MarketStore().has_daily("TST")
    (f.parent / "empty.csv").write_text("")
    r = client.post("/api/data/import/bulk", json={"path": str(f.parent / "empty.csv")})
    assert r.status_code == 422 and "the file is empty" in r.json()["detail"]
