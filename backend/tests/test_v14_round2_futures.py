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
