"""V14, second round of futures: a change of contract that cannot be told from another gap is never paid as profit; a file that carries its own clock is
read on it; years, separators and decimal marks as trading programs write them; an import asks before it replaces; what a study or a backtest says of
chance is only what its bars can show. Every bar here is SYNTHETIC. A figure is compared with a value worked out by hand or by separate code."""
from __future__ import annotations

import io
import random
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import numpy as np
import polars as pl
import pytest

from strata.data.store import MarketStore
from strata.futures import continuous, importers, quality, specs, words
from strata.futures import run as R
from strata.futures import types as T
from strata.futures import web as W
from strata.futures.store import FuturesStore
from tests.test_v14_futures import accepted, backtest, days, flat_bars, put, ran, refused, study

NY, UTC = ZoneInfo("America/New_York"), timezone.utc
q = lambda x: round(x * 4) / 4  # noqa: E731  (NQ trades in quarters)


# ----------------------------------------------------------------------------- a joined history whose file does not say when the contract changes
def joined(first: str, last: str, roll: datetime, step: float, gaps: dict[str, float] = {}, weekend: float = 30.0, seed: int = 5) -> pl.DataFrame:  # noqa: B006
    """30-minute bars of contract months joined into one history: from `roll` on every price is that of the next contract, `step` points higher.
    `gaps`: the move over the break before a trade date; without one a night moves a few points and a weekend up to `weekend`."""
    r, rows, p = random.Random(seed), [], 15000.0
    for d in days(first, last):
        p = q(p + gaps.get(str(d), r.choice((-1, 1)) * (r.uniform(.6, 1) * weekend if d.weekday() == 0 else r.uniform(2, 6))))
        t = datetime.combine(d - timedelta(days=1), time(18), NY).astimezone(UTC)
        while t < datetime.combine(d, time(17), NY).astimezone(UTC):
            if t == roll:
                p += step
            o, c = p, q(p + r.gauss(0, 12))
            rows.append({"ts": t, "open": o, "high": max(o, c) + 1, "low": min(o, c) - 1, "close": c, "volume": 100.0})
            p, t = c, t + timedelta(minutes=30)
    return pl.DataFrame(rows, schema_overrides={"ts": pl.Datetime("us", "UTC")})


def of_joined(tmp_path, df: pl.DataFrame) -> tuple[FuturesStore, pl.DataFrame]:
    fs = FuturesStore(MarketStore(tmp_path / "m"))
    fs.write_bars("import", "NQ.c.import", "30m", df, series_kind="provider_continuous", adjustment="unknown", source_stamp="start")
    return fs, fs.rolls(T.SeriesRef("import", "NQ.c.import"), "30m")


OVERNIGHT = dict(bar_minutes=30, entry={"type": "at_time", "at": "15:30"}, exits={"overnight": True, "flat_at": "09:30"}, costs={"commission_per_side": 0, "slippage_ticks": 0},
                 series={"id": "NQ.c.import", "provider": "import"})
ROLL = datetime(2026, 6, 14, 22, tzinfo=UTC)  # Sunday 18:00 New York before the third Friday, 19 June


def test_a_change_of_contract_smaller_than_an_ordinary_weekend_gap_is_not_paid_as_profit(tmp_path):
    fs, rolls = of_joined(tmp_path, joined("2026-04-20", "2026-07-31", ROLL, 134.0, {"2026-06-08": -240.0}))
    assert rolls["how"].to_list() == ["unlocated"]  # two gaps stand out: neither can be called the change
    r = ran(backtest(**OVERNIGHT), fs.m)
    assert r["status"] == "confirmed" and len(r["_trades"]) > 60
    over = [t for t in r["_trades"] if t["entry_time"] < "2026-06-14T22:00:00Z" < t["exit_time"]]
    assert over == []


def test_one_gap_that_stands_alone_is_still_taken_for_the_change_and_only_that_night_is_left_out(tmp_path):
    fs, rolls = of_joined(tmp_path, joined("2026-04-20", "2026-07-31", datetime(2026, 6, 10, 22, tzinfo=UTC), 134.0))  # a Wednesday evening
    row = rolls.row(0, named=True)
    assert rolls.height == 1 and row["how"] == "detected" and row["trade_date"] == date(2026, 6, 11) and abs(row["gap"] - 134) < 7
    held = {t["entry_trade_date"] for t in ran(backtest(**OVERNIGHT), fs.m)["_trades"] if t["exit_reason"] == "flat_at"}
    assert "2026-06-10" not in held and {"2026-06-09", "2026-06-11", "2026-06-12", "2026-06-15"} <= held


@pytest.mark.parametrize("hour, before", [(0, 4), (18, 4)])
def test_over_many_histories_no_ordinary_gap_is_called_a_change_of_contract(hour, before):
    """Two years of weekends that move far and nights that do not. A provider that changes at midnight leaves nothing to see at the daily break."""
    wrong = placed = 0
    for seed in range(4):
        r, rows = random.Random(seed), []
        expiry = [date(2025, 3, 21), date(2025, 6, 20), date(2025, 9, 19), date(2025, 12, 19), date(2026, 3, 20), date(2026, 6, 19)]
        p, true = 16000.0, set()
        for d in days("2024-12-02", "2026-07-31"):
            fat = r.gauss(0, 1) / (sum(r.gauss(0, 1) ** 2 for _ in range(4)) / 4) ** .5
            p += fat * (70 if d.weekday() == 0 else 12)
            for h in (18, 0, 9, 16):
                t = datetime.combine(d - timedelta(days=h == 18), time(h), NY).astimezone(UTC)
                if h == hour and d in {e - timedelta(days=before) for e in expiry}:
                    p += 140
                    true.add(d)
                rows.append({"ts": t, "open": p, "high": p + 1, "low": p - 1, "close": p, "volume": 1.0})
        info = T.SeriesInfo(provider="synthetic", series_id="NQ.c", root="NQ", kind="provider_continuous", res="60m", bar_seconds=3600, rolls="detected")
        from strata.futures.store import to_frame
        _, rolls = continuous.locate_rolls(to_frame(pl.DataFrame(rows, schema_overrides={"ts": pl.Datetime("us", "UTC")}), info), info, specs.get("NQ"))
        got = rolls.filter(pl.col("how") == "detected")["trade_date"].to_list()
        placed += len(got)
        wrong += sum(1 for d in got if hour != 18 or d not in true)
    assert wrong <= 1, (wrong, placed)  # 24 changes of contract; before this repair 16 to 20 ordinary gaps were called one


def test_a_result_on_a_joined_history_says_how_its_changes_of_contract_were_found(tmp_path):
    fs, _ = of_joined(tmp_path, joined("2026-04-20", "2026-07-31", datetime(2026, 6, 10, 22, tzinfo=UTC), 134.0))
    night, day = ran(backtest(**OVERNIGHT), fs.m), ran(backtest(series=OVERNIGHT["series"], bar_minutes=30), fs.m)
    said = " ".join(night["cautions"])
    assert "joins contract months" in said and "1 change was found only by the size of a price jump" in said and "is not noticed" in said
    # a plan that is out by the evening is told so among what limits it, not before its figures
    assert not any("joins contract months" in x for x in day["cautions"]) and any("joins contract months" in x for x in day["notes"])
    # no roll of the kind the program cannot know is promised to be kept out
    assert not any(x.startswith("Nothing is priced, measured or carried across a roll:") for x in night["conventions"])
    two = tmp_path / "two"
    fs, _ = of_joined(two, joined("2026-04-20", "2026-07-31", ROLL, 134.0, {"2026-06-08": -240.0}))
    said = " ".join(ran(backtest(**OVERNIGHT), fs.m)["cautions"])
    assert "no single jump stood out" in said and "found only by the size" not in said
    # one contract, or contracts joined by Strata, are told nothing of the kind
    m = MarketStore(tmp_path / "one")
    put(FuturesStore(m), "import", "NQZ2026", days("2026-11-02", "2026-11-13"), minutes=30)
    one = ran(backtest(**{**OVERNIGHT, "series": {}}), m)
    assert not any("contract months" in x for x in (*one["cautions"], *one["notes"])) and any(x.startswith("Nothing is priced, measured or carried across a roll:") for x in one["conventions"])


# ----------------------------------------------------------------------------- what a file of bars says: its clock, its years, its separators, its decimal mark
def world(first="2026-11-16", last="2026-11-20", minutes=30, seed=3) -> list[dict]:
    """A walk in quarters over whole trading days, each bar with a volume that is highest at 09:30 New York time."""
    r, rows, p = random.Random(seed), [], 21000.0
    for d in days(first, last):
        t = datetime.combine(d - timedelta(days=1), time(18), NY).astimezone(UTC)
        while t < datetime.combine(d, time(17), NY).astimezone(UTC):
            o, c = p, q(p + r.gauss(0, 9))
            rows.append({"ts": t, "open": o, "high": max(o, c) + r.choice((0, .25, 5)), "low": min(o, c) - r.choice((0, .25, 5)), "close": c,
                         "volume": 9000 if t.astimezone(NY).hour in (9, 10) else 400 + r.randrange(300)})
            p, t = c, t + timedelta(minutes=minutes)
    return rows


P4 = ("open", "high", "low", "close")
prices = lambda r, sep=",", dec=".": sep.join(f"{r[k]:.2f}".replace(".", dec) for k in P4)  # noqa: E731
ny = lambda r: r["ts"].astimezone(NY)  # noqa: E731


def read_in(tmp_path, body: str | bytes, name="f.csv", tz="America/New_York", kind="contract", **kw) -> tuple[dict, pl.DataFrame]:
    """(what the import answers, the bars it stored)."""
    p = tmp_path / name
    p.write_bytes(body if isinstance(body, bytes) else body.encode())
    return importers.tried(str(p), "NQ", kind, tz=tz, **({"contract": "NQZ2026"} if kind == "contract" else {}), **kw)


def same(got: pl.DataFrame, rows: list[dict]) -> bool:
    return [tuple(x) for x in got.select("ts", *P4).rows()] == [(r["ts"], *(r[k] for k in P4)) for r in rows]


@pytest.mark.parametrize("form", ["America/Chicago", "America/New_York", "UTC"])
def test_times_that_carry_their_own_clock_are_never_read_on_the_one_chosen(tmp_path, form):
    rows = world()
    for unit in (1, 1000, 1_000_000, 1_000_000_000):  # Unix seconds as TradingView exports them, and the finer counts
        body = "time,open,high,low,close,Volume\n" + "\n".join(f"{int(r['ts'].timestamp()) * unit},{prices(r)},{r['volume']}" for r in rows) + "\n"
        got, bars = read_in(tmp_path, body, tz=form)
        assert same(bars, rows), unit
        assert "Unix" in got["clock"] and "UTC" in got["clock"] and "was not used" in got["clock"]
    df = pl.DataFrame(rows, schema_overrides={"ts": pl.Datetime("us", "UTC")})
    for zone, unit in (("America/New_York", "us"), ("UTC", "ns"), ("Asia/Tokyo", "ms")):
        f = io.BytesIO()
        df.with_columns(pl.col("ts").dt.convert_time_zone(zone).dt.cast_time_unit(unit).alias("Timestamp")).drop("ts").write_parquet(f)
        got, bars = read_in(tmp_path, f.getvalue(), "f.parquet", tz=form)
        assert same(bars, rows) and zone in got["clock"]
    got, bars = read_in(tmp_path, "time,open,high,low,close\n" + "\n".join(f"{ny(r):%Y-%m-%dT%H:%M:%S%:z},{prices(r)}" for r in rows) + "\n", tz=form)
    assert same(bars, rows) and "UTC" in got["clock"]


def test_a_file_in_the_exchanges_own_time_is_read_on_the_clock_chosen_and_nothing_else_is_said(tmp_path):
    rows = world()
    got, bars = read_in(tmp_path, "time,open,high,low,close\n" + "\n".join(f"{r['ts'].astimezone(ZoneInfo('America/Chicago')):%Y-%m-%d %H:%M},{prices(r)}" for r in rows) + "\n", tz="America/Chicago")
    assert same(bars, rows) and got["clock"] is None


LAYOUTS = {
    "two-digit years, month first": ("DateTime,Open,High,Low,Close", lambda r: f"{ny(r):%-m/%-d/%y %H:%M},{prices(r)}"),
    "two-digit years, day first": ("DateTime,Open,High,Low,Close", lambda r: f"{ny(r):%d/%m/%y %H:%M},{prices(r)}"),
    "two-digit years, year first": ("DateTime,Open,High,Low,Close", lambda r: f"{ny(r):%y-%m-%d %H:%M},{prices(r)}"),
    "semicolons": ("DateTime;Open;High;Low;Close;Volume", lambda r: f"{ny(r):%Y%m%d %H%M%S};{prices(r, ';')};{r['volume']}"),
    "a blank after each comma": ("Date, Time, Open, High, Low, Last, Volume, NumberOfTrades", lambda r: f"{ny(r):%Y/%-m/%-d}, {ny(r):%H:%M:%S}, {prices(r, ', ')}, {r['volume']}, 5"),
    "tabs": ("<DATE>\t<TIME>\t<OPEN>\t<HIGH>\t<LOW>\t<CLOSE>", lambda r: f"{ny(r):%Y.%m.%d}\t{ny(r):%H:%M:%S}\t{prices(r, chr(9))}"),
    "a clock of 12 hours": ("Date,Open,High,Low,Close", lambda r: f"{ny(r):%-m/%-d/%Y %-I:%M %p},{prices(r)}"),
    "a clock of 12 hours, with seconds": ("Date,Time,Open,High,Low,Close", lambda r: f"{ny(r):%Y-%m-%d,%I:%M:%S %p},{prices(r)}"),
    "time as 1800": ('"Date","Time","Open","High","Low","Close"', lambda r: f"{ny(r):%m/%d/%Y,%H%M},{prices(r)}"),
    "time as 930": ("Date,Time,Open,High,Low,Close", lambda r: f"{ny(r):%Y%m%d},{int(ny(r).strftime('%H%M'))},{prices(r)}"),
    "time as 93000": ("Date,Time,Open,High,Low,Close", lambda r: f"{ny(r):%Y%m%d},{int(ny(r).strftime('%H%M%S'))},{prices(r)}"),
    "one number for date and time": ("DateTime,Open,High,Low,Close", lambda r: f"{ny(r):%Y%m%d%H%M%S},{prices(r)}"),
    "a decimal comma": ("Date;Time;Open;High;Low;Close", lambda r: f"{ny(r):%d.%m.%Y;%H:%M};{prices(r, ';', ',')}"),
    "a decimal comma and dots": ("Date;Time;Open;High;Low;Close", lambda r: f"{ny(r):%d.%m.%Y;%H:%M};" + ";".join(f"{r[k]:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".") for k in P4)),
    "thousands marked": ("Time,Open,High,Low,Close", lambda r: f"{ny(r):%Y-%m-%d %H:%M}," + ",".join(f'"{r[k]:,.2f}"' for k in P4)),
    "month names": ("Date,Time,Open,High,Low,Close", lambda r: f"{ny(r):%d-%b-%Y,%H:%M},{prices(r)}"),
}


@pytest.mark.parametrize("what", LAYOUTS)
@pytest.mark.parametrize("span", [("2026-11-16", "2026-11-20"), ("2026-11-02", "2026-11-12")], ids=["days above 12", "days up to 12"])
def test_the_layouts_of_common_programs_are_read_as_they_are_meant(tmp_path, what, span):
    head, line = LAYOUTS[what]
    rows = world(*span)
    got, bars = read_in(tmp_path, head + "\n" + "\n".join(line(r) for r in rows) + "\n")
    assert same(bars, rows), (what, got["first"], got["last"], got["quality"]["warnings"])


def test_a_date_that_can_be_read_both_ways_is_read_the_way_its_days_follow_one_another_and_that_is_said(tmp_path):
    rows = world("2026-11-02", "2026-11-12")
    head = "DateTime,Open,High,Low,Close\n"
    got, bars = read_in(tmp_path, head + "\n".join(f"{ny(r):%d/%m/%Y %H:%M},{prices(r)}" for r in rows) + "\n")
    assert same(bars, rows)
    said = {f["kind"]: f["words"] for f in got["quality"]["findings"]}["order_of_date"]
    assert "01/11/2026" in said and "day first" in said and "1 November 2026" in said
    got, bars = read_in(tmp_path, head + "\n".join(f"{ny(r):%m/%d/%Y %H:%M},{prices(r)}" for r in rows) + "\n")
    assert same(bars, rows) and "order_of_date" not in {f["kind"] for f in got["quality"]["findings"]}
    # one day alone cannot tell: read month first, as most programs write it, and said
    one = [r for r in world("2026-11-03", "2026-11-03") if ny(r).day == 3]
    got, bars = read_in(tmp_path, head + "\n".join(f"{ny(r):%m/%d/%Y %H:%M},{prices(r)}" for r in one) + "\n")
    assert same(bars, one)
    said = {f["kind"]: f["words"] for f in got["quality"]["findings"]}["order_of_date"]
    assert "month first" in said and "3 November 2026" in said and "2026-11-03" in said


@pytest.mark.parametrize("body, words", [
    ("20261116 093000;21000.25;21001;20999;21000;5\n20261116 093100;21000.25;21001;20999;21000;5\n", ["no line that names its columns", "DateTime;Open;High;Low;Close;Volume"]),
    ("11/16/2026,09:30,21000.25,21001,20999,21000,5\n11/16/2026,09:31,21000.25,21001,20999,21000,5\n", ["no line that names its columns", "Date,Time,Open,High,Low,Close,Volume"]),
    ("time,open,high,low,close\n2026-11-16 09:30,21000,25,21001,25,20999,25,21000,25\n", ["more values than", "semicolons"]),
    ("Date;Open;High;Low;Close\n16.11.2026 09:30;21,000;21,001;20,999;21,000\n16.11.2026 09:31;21,000;21,001;20,999;21,000\n", ["21,000", "21000.25"]),
    ("time,open,high,low,close\nMonday half past nine,21000,21001,20999,21000\n", ["data row 1", "Monday half past nine", "2026-12-01 09:30"]),
    ("time,open,high,low,close\n1.2.3,21000,21001,20999,21000\n", ["data row 1", "2026-12-01 09:30"]),
    ("time,open,high,low,close\n09:30,21000,21001,20999,21000\n09:31,21000,21001,20999,21000\n", ["a time but no date"]),
    ("time,open,high,low,close\n2026-11-16 09:30,21000250000000,21001000000000,20999000000000,21000000000000\n2026-11-16 09:31,21000250000000,21001000000000,20999000000000,21000000000000\n", ["21,000,000,000,000", "21000.25"]),
    ("time,open,high,low,close\n1926-11-16 09:30,21000,21001,20999,21000\n1926-11-16 09:31,21000,21001,20999,21000\n", ["none of the 2 rows is a bar", "before 1970"]),
])
def test_a_file_that_cannot_be_read_is_told_what_to_change_never_the_librarys_own_words(tmp_path, body, words):
    with pytest.raises(ValueError) as e:
        read_in(tmp_path, body)
    said = str(e.value)
    assert all(w in said for w in words), said
    assert not any(w in said.lower() for w in ("schema", "polars", "dtype", "truncate", "infer", "parse dates", "i64")), said


def test_a_two_digit_year_is_a_year_of_this_century_and_an_old_file_keeps_its_own(tmp_path):
    line = lambda y: f"12/01/{y} 09:30,21000,21001,20999,21000\n12/01/{y} 09:31,21000,21001,20999,21000\n12/18/{y} 09:32,21000,21001,20999,21000\n"  # noqa: E731
    for y, year in (("25", 2025), ("99", 1999)):
        got, bars = read_in(tmp_path, "time,open,high,low,close\n" + line(y))
        assert bars["ts"].dt.year().unique().to_list() == [year]


def test_daily_bars_keep_the_trade_date_the_file_means(tmp_path):
    kw = dict(kind="provider_continuous", label="d", res="1d")
    body = "Date,Open,High,Low,Close\n2026-11-16,21000,21010,20990,21005\n2026-11-17,21005,21010,20990,21000\n"
    for tz in ("UTC", "America/Chicago", "Asia/Tokyo"):
        _, bars = read_in(tmp_path, body, tz=tz, **kw)
        assert [str(d) for d in bars["date"].to_list()] == ["2026-11-16", "2026-11-17"], tz
    # a daily bar dated by the moment its session begins: Sunday 15 November 18:00 New York is the trading day of Monday the 16th
    stamp = [int(datetime(2026, 11, d, 23, tzinfo=UTC).timestamp()) for d in (15, 16)]
    _, bars = read_in(tmp_path, "time,open,high,low,close\n" + "\n".join(f"{t},21000,21010,20990,21005" for t in stamp) + "\n", tz="America/Chicago", **kw)
    assert [str(d) for d in bars["date"].to_list()] == ["2026-11-16", "2026-11-17"]


# ----------------------------------------------------------------------------- what the import page may call right, and what it must say first
def written(rows: list[dict], zone: str, peak: int) -> str:
    """The bars on one city's clock, most contracts traded in one New York hour."""
    return "time,open,high,low,close,volume\n" + "\n".join(f"{r['ts'].astimezone(ZoneInfo(zone)):%Y-%m-%d %H:%M},{prices(r)},{9000 if ny(r).hour == peak else 300}" for r in rows) + "\n"


regular = lambda rows: [r for r in rows if time(9, 30) <= ny(r).time() < time(16)]  # noqa: E731
findings = lambda got: {f["kind"]: f["words"] for f in got["quality"]["findings"]}  # noqa: E731


@pytest.mark.parametrize("hours, zone, chosen, peak, why", [
    ("all", "America/New_York", "America/Chicago", 9, "daily halt"),        # an hour late: the busiest hour is 10:00, which looks right
    ("all", "UTC", "America/Chicago", 9, "daily halt"),                     # six hours late: 15:00 looks right too
    ("regular", "America/Chicago", "America/New_York", 10, "starts at 08:30"),  # an hour early: 9:00
    ("regular", "America/New_York", "America/Chicago", 9, "starts at 10:30")])
def test_a_clock_read_an_hour_or_six_wrong_is_not_called_right(tmp_path, hours, zone, chosen, peak, why):
    rows = world(minutes=10)
    got, bars = read_in(tmp_path, written(rows if hours == "all" else regular(rows), zone, peak), tz=chosen)
    check = got["quality"]["timezone_check"]
    assert check["busiest_ny_hour"] in (9, 10, 15) and check["ok"] is False and not check.get("words")
    assert why in findings(got)["time_zone"] and "clock" in findings(got)["time_zone"]


@pytest.mark.parametrize("hours", ["all", "regular"])
@pytest.mark.parametrize("zone", ["America/New_York", "America/Chicago", "UTC"])
def test_a_clock_read_rightly_is_said_with_what_shows_it(tmp_path, hours, zone):
    rows = world(minutes=10)
    got, _ = read_in(tmp_path, written(rows if hours == "all" else regular(rows), zone, 9), tz=zone)
    check = got["quality"]["timezone_check"]
    assert check["ok"] is True and "time_zone" not in findings(got)
    assert ("a day starts at 18:00" if hours == "all" else "a day starts at 09:30") in check["words"] and "read rightly" in check["words"]


FORM = {"root": "NQ", "kind": "contract", "contract": "NQZ2026", "tz": "America/New_York", "stamp": "start"}


@pytest.fixture
def data(tmp_path):
    from strata import config
    before = config.get_settings().data_dir
    config.override_settings(data_dir=tmp_path / "data")
    W._quality_cache.clear()
    yield FuturesStore(MarketStore())
    config.override_settings(data_dir=before)
    W._quality_cache.clear()


def test_prices_of_another_instrument_are_said_first(data):
    rows = world()
    data.write_bars("cnbc", "NQZ2026", "30m", pl.DataFrame(rows, schema_overrides={"ts": pl.Datetime("us", "UTC")}), series_kind="contract", adjustment="none", source_stamp="start")
    es = [{**r, **{k: q(r[k] * .3) for k in P4}} for r in rows]
    p = W.preview_import("es.csv", written(es, "America/New_York", 9).encode(), FORM)
    first = p["quality"]["findings"][0]
    assert first["kind"] == "other_prices" and "70% below" in first["words"] and "NQZ2026" in first["words"] and "another instrument" in first["words"]
    assert p["quality"]["warnings"][0] == first["words"]
    # the same instrument in another month, or priced as its micro, stands beside it: nothing is said
    for form, shift in ((FORM, 0), ({**FORM, "contract": "NQH2027"}, 210), ({**FORM, "root": "MNQ", "contract": "MNQZ2026"}, 0)):
        p = W.preview_import("nq.csv", written([{**r, **{k: r[k] + shift for k in P4}} for r in rows], "America/New_York", 9).encode(), form)
        assert "other_prices" not in {f["kind"] for f in p["quality"]["findings"]}


def test_a_column_that_names_another_instrument_is_listened_to(tmp_path):
    rows = world()
    line = lambda r, name, k=1.0: f"{name},{ny(r):%Y-%m-%d %H:%M}," + ",".join(str(q(r[c] * k)) for c in P4)  # noqa: E731
    head = "Symbol,DateTime,Open,High,Low,Close\n"
    with pytest.raises(ValueError, match="2 instruments at the same times .ESZ6, NQZ6."):
        read_in(tmp_path, head + "\n".join(x for r in rows for x in (line(r, "NQZ6"), line(r, "ESZ6", .3))) + "\n")
    got, _ = read_in(tmp_path, head + "\n".join(line(r, "ESZ6", .3) for r in rows) + "\n")
    assert "names its rows ESZ6, and you chose NQ" in findings(got)["other_name"]
    half = len(rows) // 2
    got, _ = read_in(tmp_path, head + "\n".join(line(r, "NQU6" if i < half else "NQZ6") for i, r in enumerate(rows)) + "\n")
    assert "2 contracts one after the other" in findings(got)["several_names"]
    for name, kind in (("NQZ6", "contract"), ("CME_MINI:NQ1!", "contract"), ("anything", "contract")):
        got, bars = read_in(tmp_path, head + "\n".join(line(r, name) for r in rows) + "\n", kind=kind)
        assert same(bars, rows) and not {"other_name", "several_names"} & set(findings(got))
    got, bars = read_in(tmp_path, head + "\n".join(line(r, "NQU6" if i < half else "NQZ6") for i, r in enumerate(rows)) + "\n", kind="provider_continuous", label="x")
    assert same(bars, rows) and not {"other_name", "several_names"} & set(findings(got))  # contract months joined: what the file is said to hold


def test_storing_never_replaces_more_than_the_preview_said(data):
    rows, half = world(), 100
    stored = lambda: data._read_stored(data.keys()[0]).sort("ts").select("ts", *P4).rows()  # noqa: E731
    body = lambda part, up=0.0: written([{**r, "close": r["high"]} if up else r for r in part], "America/New_York", 9).encode()  # noqa: E731
    first, second = W.preview_import("a.csv", body(rows[:half]), FORM), None
    W.commit_import(first["token"])
    second = W.preview_import("b.csv", body(rows[half:]), FORM)
    assert second["existing"]["replaced_bars"] == 0
    other = W.preview_import("c.csv", body(rows[half:], 1.0), FORM)  # another window stores the same times meanwhile
    assert W.commit_import(other["token"])["merged"]["replaced_bars"] == 0  # nothing is replaced: nothing to confirm
    held = stored()
    for tick in (False, True):  # the tick was for what the preview said
        with pytest.raises(W.WebError) as e:
            W.commit_import(second["token"], tick)
        assert e.value.status == 409 and stored() == held
        assert "Nothing was stored" in e.value.message and f"would now replace {len(rows) - half}" in e.value.message and "Read the file again" in e.value.message
    again = W.preview_import("b.csv", body(rows[half:]), FORM)
    assert again["existing"]["replaced_bars"] == len(rows) - half
    with pytest.raises(W.WebError):
        W.commit_import(again["token"], False)
    assert W.commit_import(again["token"], True)["merged"]["replaced_bars"] == len(rows) - half and stored() == [(r["ts"], *(r[k] for k in P4)) for r in rows]
