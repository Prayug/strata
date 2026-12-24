"""V14, third round: the findings of the walk through the product as an owner uses it. Imports of the Data page first."""
from __future__ import annotations

import contextlib
import json
import re
from datetime import date, timedelta
from types import SimpleNamespace

import polars as pl
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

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


# ----------------------------------------------------------------------------- 10: a refusal on a page is a sentence for the owner
CANDLE = {"kind": "backtest", "symbol": "SPY",
          "positions": [{"label": side, "legs": [{"id": "a", "side": "buy", "right": right, "strike": {"type": "atm"}, "expiration": {"days": 0}}],
                         "when": [{"type": "compare", "left": {"type": "price", "at": "09:35"}, "op": op, "right": {"type": "open"}}]}
                        for side, right, op in (("Call after a green candle", "call", ">"), ("Put after a red candle", "put", "<"))],
          "entry": {"at": ["09:35"], "max_open": 1}, "exits": {"time": "15:30"}, "size": {"type": "contracts", "value": 1}, "costs": {"commission_per_contract": 0.7, "slippage_percent": 3}}


def _refused(**change):
    """What the check of a plan says of this change, in the assistant's words and in the page's."""
    from strata.api import refusals as RF
    from strata.plan import schema as S
    from strata.plan import toolkit as TK
    from strata.plan import validate as V
    plan = json.loads(json.dumps(CANDLE))
    for path, value in change.items():
        cur, keys = plan, [int(k) if k.isdigit() else k for k in path.split("__")]
        for k in keys[:-1]:
            cur = cur[k]
        cur[keys[-1]] = value
    try:
        said = [{"path": p.path, "message": p.message} for p in V.check(S.Backtest.model_validate(plan))]
    except ValidationError as e:
        said = TK.explain(e, plan)
    assert said, change
    return said, RF.page({"valid": False, "message": "The plan cannot be calculated as written.", "problems": said, "hint": "Nothing was run."})


@pytest.mark.parametrize("change, page", [
    ({"entry__at": ["09:30"]}, ["The price at 09:35 is not known yet when the trade is entered at 09:30. Enter later, or use an earlier price.",
                                "At 09:30 no option has traded yet, so no trade can be entered then. The first minute with prices is 09:31."]),
    ({"exits__time": "09:00"}, ["09:00 New York time is outside the trading day, which runs from 09:30 to 16:00 New York time. Prices before and after it are not stored. "
                                "If you meant Pacific time, write 12:00."]),
    ({"exits__time": "17:00"}, ["17:00 New York time is outside the trading day, which runs from 09:30 to 16:00 New York time. Prices before and after it are not stored."]),
    ({"exits__time": "09:35"}, ["The trade would be closed at 09:35, the moment it is entered. Close it later, or enter it earlier."]),
    ({"entry__at": ["15:45"]}, ["The trade would be closed at 15:30, before it is entered at 15:45. Close it later, or enter it earlier."]),
    ({"size__value": 0}, ["Write a number above 0."]),
    ({"size__value": 1.5}, ["A number of contracts is a whole number, at most 1000."]),
    ({"costs__commission_per_contract": -1}, ["Write 0 or more."]),
    ({"costs__slippage_percent": 500}, ["Write 25 or less."]),
    ({"exits__time": "12:75"}, ["Write the time in hours and minutes, such as 09:45 or 15:30."]),
    ({"exits__stop_loss": {"percent": 150}}, ["A bought option can lose at most what it cost, so a stop at more than 100% is never reached. Write a smaller percentage, or leave the stop empty."]),
    ({"exits__stop_loss": {"multiple": 2}}, ["A bought option is stopped below what was paid, and 2 times that is not below it. Write less than 1."]),
    ({"exits__sessions_later": 1}, ["The option expires before the trade would be closed, 1 trading day after it is entered. Choose a later expiration, or close it sooner."]),
])
def test_a_refused_change_is_said_in_the_owners_words(change, page):
    said, out = _refused(**change)
    assert [p["message"] for p in out["problems"]] == page
    assert out["message"] == "This cannot be calculated as it is." and not out["hint"]


FOR_THE_ASSISTANT = re.compile(r"`|\{|\}|the user|assumptions|describe_data|[a-z]_[a-z]|\"[a-z]+\"|guide|input should", re.I)


@pytest.mark.parametrize("change", [
    {"prices": "end_of_day"}, {"exits__profit_target": {"multiple": 0.5}}, {"exits__stop_loss": {"multiple": 2}}, {"size": {"type": "risk_percent", "value": 1, "basis": "stop_loss"}},
    {"positions__0__legs__0__strike": {"type": "delta"}}, {"positions__0__legs__0__colour": "red"}, {"exits": {}}, {"entry__at": ["06:35"]}, {"entry__at": ["08:30"]}, {"entry__at": ["02:00"]},
    {"entry__where": [{"type": "compare", "left": {"type": "close"}, "op": ">", "right": {"type": "open"}}]}, {"entry__where": [{"type": "compare", "left": {"type": "volume"}, "op": ">", "right": 5}]},
    {"entry__where": [{"type": "compare", "left": {"type": "vix", "day": 0}, "op": ">", "right": 20}]}, {"entry__where": [{"type": "compare", "left": {"type": "open"}, "op": ">", "right": {"type": "volume", "day": -1}}]},
    {"entry__where": [{"type": "moonphase"}]}, {"positions": []}, {"symbol": 5}, {"exits__time": {"clock": "15:30", "zone": "Mars/Base"}},
])
def test_no_refusal_reaches_a_page_in_words_meant_for_the_assistant(change):
    said, out = _refused(**change)
    for p in out["problems"]:
        assert p["message"] and not FOR_THE_ASSISTANT.search(p["message"]), (p["message"], [x["message"] for x in said])
        assert p["message"][0].isupper() or p["message"][0].isdigit(), p["message"]
        assert p["message"][-1] in ".!?", p["message"]


def test_the_routes_of_a_page_use_the_pages_words_and_the_tools_keep_theirs(monkeypatch):
    from strata.api import plan_api
    said, page = _refused(entry__at=["09:30"])

    class Kit:
        def call(self, name, args):
            if name == "check_plan":
                return {"valid": False, "message": "The plan cannot be calculated as written.", "problems": said}
            return {"error": {"kind": "invalid_plan", "message": "The plan cannot be calculated as written.", "problems": said}}

        def made_by(self, who):
            return contextlib.nullcontext()
    monkeypatch.setattr(plan_api, "_kit", lambda: Kit())
    web = TestClient(FastAPI())
    web.app.include_router(plan_api.router)
    want = [p["message"] for p in page["problems"]]
    assert [p["message"] for p in web.post("/api/plan/check", json={"plan": CANDLE}).json()["problems"]] == want
    r = web.post("/api/plan/run", json={"plan": CANDLE})
    assert r.status_code == 422 and [p["message"] for p in r.json()["error"]["problems"]] == want
    assert "`" in said[0]["message"]                                                  # the assistant's own words are as they were


# ----------------------------------------------------------------------------- 15: the first question, calculated twice
def _trade(day, entry, out, reason, pnl, strike, paid, got, fees=1.3):
    return {"entry_time": f"{day}T{entry}:00", "exit_time": f"{day}T{out}:00" if out else None, "exit_reason": reason, "pnl": pnl, "fees": fees, "entry_spot": 400.0,
            "legs": [{"right": "C", "strike": strike, "expiration": day, "entry_price": paid, "exit_price": got, "price_source": None}]}


def test_a_trade_held_to_the_end_is_one_trade_whatever_each_calculation_calls_that_end():
    from strata.research import usecase as U
    day = "2026-10-22"
    ours = _trade(day, "09:31", "16:00", "time_exit", -176.65, 509.0, 1.76, 0.0, fees=.65)
    theirs = _trade(day, "09:31", None, "open", -176.65, 509.0, 1.76, None, fees=.65)
    assert U.same_trade(ours, theirs, day)
    assert not U.same_trade(ours, {**theirs, "pnl": -170.0}, day)                                                    # other money
    assert not U.same_trade(ours, _trade(day, "09:32", None, "open", -176.65, 509.0, 1.76, None, fees=.65), day)     # entered at another minute
    assert not U.same_trade(ours, _trade(day, "09:31", None, "open", -176.65, 510.0, 1.76, None, fees=.65), day)     # another strike
    # closed before the end: at the same minute and price, or it is another trade
    a, b = _trade(day, "09:32", "10:39", "underlying_target", 281.7, 378.0, 1.16, 3.99), _trade(day, "09:32", "10:36", "underlying_target", 255.7, 378.0, 1.16, 3.73)
    assert U.same_trade(a, dict(a), day) and not U.same_trade(a, b, day)
    # sold at the last moment for what was paid out at the end is not held to the end: the names stay apart only while the money does
    early = "2026-11-27"                                                                                             # the exchange closes at 13:00
    assert U.held_to_the_end(_trade(early, "09:31", "13:00", "time_exit", -1.0, 5.0, .1, .1), early) and not U.held_to_the_end(_trade(early, "09:31", "12:55", "time_exit", -1.0, 5.0, .1, .1), early)


def test_the_second_calculation_settles_what_it_could_not_sell():
    from strata.research import usecase as U
    t = _trade("2026-01-29", "09:31", None, "open", -194.65, 402.0, 1.94, None, fees=.65)
    got = U._settled_by_hand(t, 405.19)
    assert got["pnl"] == round((3.19 - 1.94) * 100 - .65, 2) and got["legs"][0]["exit_price"] == 3.19
    assert U._settled_by_hand(t, 401.0)["pnl"] == -194.65 and U._settled_by_hand(t, None) == {}


def test_a_report_stored_earlier_is_read_by_the_same_rule_and_not_rewritten(tmp_path, monkeypatch):
    from strata import config
    from strata.research import usecase as U
    monkeypatch.setattr(config, "get_settings", lambda: SimpleNamespace(data_dir=tmp_path))
    day = "2026-10-22"
    row = {"date": day, "agree": False, "engine": _trade(day, "09:31", "16:00", "time_exit", -176.65, 509.0, 1.76, 0.0, fees=.65), "reference": _trade(day, "09:31", None, "open", -176.65, 509.0, 1.76, None, fees=.65)}
    f = tmp_path / "reports" / "usecase.json"
    f.parent.mkdir()
    f.write_text(json.dumps({"thresholds": [{"threshold_pct": 3.0, "counts": {"agree": 4, "disagree": 1}, "sessions": [row]}],
                             "notes": ['A session is "priced" only when its entry and exit were both taken from stored option observations. Nothing is modelled.', "Another."]}))
    was = f.read_text()
    rep = U.saved()
    assert rep["thresholds"][0]["counts"] == {"agree": 5, "disagree": 0} and rep["thresholds"][0]["sessions"][0]["agree"] is True
    assert "held to the close of its last day" in rep["notes"][0] and rep["notes"][1] == "Another." and f.read_text() == was


def test_two_presses_are_one_run_of_the_first_question(monkeypatch):
    from strata.api import v6_api
    made, sent, state = [], [], {}
    monkeypatch.setattr(v6_api, "_RUNNING", {})
    monkeypatch.setattr(v6_api, "db", SimpleNamespace(create_run=lambda *a: made.append(a) or f"run{len(made)}"))
    monkeypatch.setattr(v6_api, "_jobs", lambda: SimpleNamespace(submit=lambda rid, *a: (sent.append(rid), state.update({rid: {"status": "queued"}})), snapshot=state.get))
    assert v6_api.usecase_run() == {"run_id": "run1"} and v6_api.usecase_run() == {"run_id": "run1", "running": True}
    state["run1"]["status"] = "done"
    assert v6_api.usecase_run() == {"run_id": "run2"} and sent == ["run1", "run2"]


# ----------------------------------------------------------------------------- 18: the title of a notebook
def test_the_title_of_a_notebook_ends_with_a_whole_word(tmp_settings):  # noqa: F811
    from strata.api.app import app
    asked = "How often does SPY close above its open after three green days in a row, and by how much does it move until the next close?"
    with TestClient(app) as web:
        made = web.post("/api/ai/sessions", json={"title": asked}).json()
        assert made["title"].endswith("\u2026") and len(made["title"]) <= 80 and asked.startswith(made["title"][:-1] + " ")
        assert web.patch(f"/api/ai/sessions/{made['id']}", json={"title": "Three green days"}).status_code == 200
        assert next(x for x in web.get("/api/ai/sessions").json() if x["id"] == made["id"])["title"] == "Three green days"


# ----------------------------------------------------------------------------- 20: what is known of a stored trade, on the account page
def test_the_account_page_says_in_plain_words_how_much_is_known_of_a_trade():
    from strata.account import tools as AT
    from strata.account.simulate import simulate
    from strata.api.account_api import _plain
    from tests.test_v13_account_simulate import R, T
    static, trailing = R(drawdown={"kind": "static", "amount": 1000}), R(drawdown={"kind": "trailing_intraday", "amount": 1000})
    said = [AT.DETAIL_OF_STORED, AT.DETAIL_OF_FUTURES]
    said += simulate(static, [T("2025-03-03", -500)])["why_not_decided"] + simulate(static, [T("2025-03-03", -500), T("2025-03-04", -100)])["why_not_decided"]
    said += simulate(trailing, [T("2025-03-03", 0, mae=-900, mfe=600)])["why_not_decided"]
    page = [_plain(x) for x in said]
    assert len(page) >= 5 and all(a != b for a, b in zip(said, page))
    assert not [x for x in page if re.search(r"mae|mfe|marks|unrealised|conservative|optimistic", x)]
    assert page[2].startswith("Of one of the trades taken only the result is stored, not how far it went") and page[3].startswith("Of 2 of the trades taken only the result is stored, not how far they went")
    assert _plain("Any other sentence.") == "Any other sentence."


# ----------------------------------------------------------------------------- 20: the file of a study's days
from tests.test_v14_results import closed, kit, library_routes, read_table  # noqa: E402,F401  (a small store of daily bars, every third day a fall)


def test_the_file_of_days_has_each_days_moves_and_every_rules_own_answer(kit, monkeypatch):  # noqa: F811
    """As the page lists them: what each rule said of a day, and how far the price went between the moments it is about."""
    monkeypatch.setattr("strata.api.plan_api._kit", lambda: kit)
    down = {"type": "compare", "left": "close", "op": "<", "right": "open"}
    groups = [{"label": "Up", "where": []}, {"label": "Always down", "where": [], "measure": {"type": "frequency", "outcome": down}}]
    rid = kit.call("run_study", {"plan": {**closed(0, 9), "groups": groups}})["result_id"]
    head, rows = read_table(library_routes().get(f"/api/lib/results/{rid}/sessions.csv"))
    assert head == ["session", "the close is above the open", "Always down: the close is below the open", "Open to close (%)", "group", "result id"]
    assert [(r["the close is above the open"], r["Always down: the close is below the open"], float(r["Open to close (%)"])) for r in rows] == [("no", "yes", -1.0) if i % 3 == 0 else ("yes", "no", 1.0) for i in range(10)]
    # a value that is the move itself is not written twice, and moves that cannot be read leave the days as they were
    value = kit.call("run_study", {"plan": {**closed(0, 9), "measure": {"type": "statistics", "value": {"type": "change", "from": "open", "to": "close", "unit": "percent"}}}})["result_id"]
    assert read_table(library_routes().get(f"/api/lib/results/{value}/sessions.csv"))[0] == ["session", "the percent change from the open to the close (%)", "result id"]
    monkeypatch.setattr("strata.plan.moves.moves", lambda rec, kit: {"columns": [], "rows": {}, "why": "The stored prices have changed", "groups": []})
    assert read_table(library_routes().get(f"/api/lib/results/{rid}/sessions.csv"))[0] == ["session", "the close is above the open", "Always down: the close is below the open", "group", "result id"]
