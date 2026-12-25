"""V15, engine 7.4.0: is the nearest stored strike the nearest listed one? One implementation for the engine and the independent check
(strata/core/ladder.py), and the store's own evidence decides: one request to the provider's list of contracts that named two neighbours proves
that nothing is listed between them. Before, a half dollar anywhere in the expiration made the rule ask for $0.50 strikes that did not exist, and
valid days were left out without a word (SPY 2024-04-26, 507; 570 of 573 such refusals at the money in the stored data). SYNTHETIC stores."""
from __future__ import annotations

import random
from datetime import datetime, timezone

import numpy as np
import polars as pl
import pytest

from strata.core.ladder import Ladder
from strata.data.store import MarketStore
from strata.engine import selection as SEL
from strata.engine.models import LegSpec, StrikeSel
from strata.plan import affected as AF
from strata.plan import audit as A
from strata.plan import backtest as B
from strata.plan import schema as S
from tests import fix_a_fixture as fx
from tests.test_v14_options import ATM, D, leg, one_day, rng

GAP = B.STRIKE_IN_GAP
LIST = "Alpaca /v2/options/contracts"
MADE_UP = "constructed from the OCC symbol (definition no longer listed)"


def on_ladder(root, spot, puts, strike=ATM, symbol="SPY", calls=None, request=lambda k: 1, asked=None, source=LIST, defined=(), second=None) -> dict:
    """One entry at 10:00 with the underlying at `spot`. Every put in `puts` and call in `calls` (the same strikes unless told) trades at 10:00 and
    15:00. `request(strike)` numbers the request to the provider's list that named it (None: not recorded); `asked`: the moment of the session at
    which a question asked for them; `defined`: strikes the store holds a definition of and no price; `second`: another leg."""
    calls = puts if calls is None else calls
    prints = [(D, end, k, r, D, 1.0) for r, ks in (("P", puts), ("C", calls)) for k in ks for end in ("10:00", "15:00")]
    st = fx.build(root, [D], lambda d, i: spot, prints, symbol=symbol)
    ds = st.option_dataset(symbol, "trade")
    path = st.dataset_dir(ds) / "index.parquet"
    ix = pl.read_parquet(path)
    at = [None if (n := request(k)) is None else datetime(2026, 1, 2, 3, 0, n, tzinfo=timezone.utc) for k in ix["strike"].to_list()]
    ix = ix.with_columns(pl.Series("fetched_at", at, dtype=pl.Datetime("us", "UTC")))
    ix.write_parquet(path)
    if asked:
        ix.select("date", "occ", "fetched_at").with_columns(pl.lit(fx.et_epoch(D, asked), dtype=pl.Int64).alias("asked_ts")).write_parquet(path.with_name("asked.parquet"))
    rows = ix.select("occ", "expiration", "strike", "right")
    if defined:
        more = [{"occ": fx.SRC.occ_symbol(symbol, D, "P", float(k)), "expiration": D, "strike": float(k), "right": "P"} for k in defined]
        rows = pl.concat([rows, pl.DataFrame(more, schema=rows.schema)])
    if source:
        st.write_contracts(ds, rows.with_columns(pl.lit(100.0).alias("multiplier"), pl.lit(source).alias("source")))
    legs = [leg(strike)] + ([leg(second, id_="q")] if second else [])
    return fx.run(MarketStore(st.root), fx.plan(symbol=symbol, period=one_day(), legs=legs, entry={"at": ["10:00"]}, exits={"time": "15:00"}), real_audit=True)


def answer(r: dict) -> tuple:
    """(status, the strikes traded or why there was no trade)."""
    return r["status"], [l["strike"] for t in r["_trades"] for l in t["legs"]] or [s["reason"] for s in r["entries"]["skipped"]]


QQQ = [422, 422.28, 422.78, 423, 423.78, 424, 424.78, 425]  # QQQ, 2024-01-26: strikes moved by a special distribution beside the new ones
SHOWN = {  # the price, the strikes one request named, the leg, the strikes that must be traded
    "a half dollar far away": (507.30, [497.5] + rng(500, 515), ATM, None, [507]),  # 507.50 would be nearer, and is not listed
    "half dollars in one part": (532.80, rng(500, 520, 0.5) + rng(521, 545), ATM, None, [533]),
    "a strike the exchange did not list": (548.69, [541, 544, 547, 550, 553], ATM, None, [550]),  # as on SPY 2025-03-31: 547, then 550
    "strikes moved by a distribution": (424.63, QQQ, ATM, None, [424.78]),  # the engine took it and the check withheld the whole answer
    "beside a moved strike": (423.10, QQQ, ATM, None, [423]),
    "a fixed strike": (507.0, [497.5] + rng(500, 515), {"type": "fixed", "strike": 507.4}, None, [507]),
    "counted over what is listed": (507.10, [497.5, *rng(500, 508), 510, 511], {"type": "atm", "strikes": 2}, None, [510]),
    "counted from another leg": (507.10, [497.5, *rng(500, 508), 510, 511], ATM, {"type": "from_leg", "leg": "p", "strikes": 2}, [507, 510]),
}


@pytest.mark.parametrize("name", SHOWN)
def test_neighbours_that_one_request_named_have_nothing_between_them(tmp_path, name):
    spot, stored, strike, second, want = SHOWN[name]
    symbol = "QQQ" if stored is QQQ else "SPY"
    assert answer(on_ladder(tmp_path, spot, stored, strike, symbol, second=second)) == ("confirmed", want)


HOLES = {  # the price, the strikes stored, and what is known of them
    "two downloads": (518.61, rng(490, 496) + rng(524, 540), {"request": lambda k: 1 if k < 500 else 2}),  # SPY, 2025-04-10
    "two downloads, one dollar apart": (548.69, [545, 546, 547, 550, 551], {"request": lambda k: 1 if k < 550 else 2}),
    "a half dollar may be listed": (507.30, [497.5] + rng(500, 515), {"request": lambda k: 1 if k <= 507 else 2}),
    "the download did not record it": (548.69, [544, 547, 550, 553], {"request": lambda k: None}),
    "names the application made up": (548.69, [544, 547, 550, 553], {"source": MADE_UP}),
    "no definitions": (548.69, [544, 547, 550, 553], {"source": None}),
    "a definition without a price": (548.69, [544, 547, 550, 553], {"defined": [549]}),
    "a call that is no put": (548.69, [544, 547, 550, 553], {"calls": [544, 547, 549, 550, 553]}),
    "a question that kept some of the strikes": (548.69, [544, 547, 550, 553], {"asked": "09:45"}),  # a run around each leg: a hole can lie between two
    "a question that kept only puts": (548.69, [544, 547, 550, 553], {"calls": []}),
}


@pytest.mark.parametrize("name", HOLES)
def test_a_hole_is_still_refused(tmp_path, name):
    spot, stored, known = HOLES[name]
    assert answer(on_ladder(tmp_path, spot, stored, **known)) == ("empty", [GAP])


@pytest.mark.parametrize("name", ["two downloads", "a half dollar may be listed", "a definition without a price"])
def test_the_independent_check_refuses_the_same_holes(tmp_path, monkeypatch, name):
    """The engine is made to trade across the hole: the check, which asks the same rule with its own list of strikes and its own price, withholds."""
    monkeypatch.setattr(SEL, "_in_hole", lambda *a, **k: None)
    spot, stored, known = HOLES[name]
    r = on_ladder(tmp_path, spot, stored, **known)
    assert r["status"] == "withheld" and [c["name"] for c in r["check"]["checks"] if not c["ok"]] == ["strikes"]


def test_a_question_that_kept_a_run_shows_its_own_neighbours(tmp_path):
    """A question asked at 09:45 keeps the strikes next to the one it wants, without a gap: two of them a dollar apart have nothing between."""
    assert answer(on_ladder(tmp_path, 507.30, [502.5, *rng(505, 510)], asked="09:45", calls=[])) == ("confirmed", [507])


def test_the_engine_and_the_check_cannot_disagree():
    """Ladders put together at random: whole dollars with holes, half dollars in a part, strikes moved by a distribution, from one, two or unknown
    requests. The strike the engine takes is one the check lets pass, and where the engine takes none the check refuses the nearest stored one."""
    r, seen = random.Random(15), {"taken": 0, "refused": 0}
    for _ in range(4000):
        whole = [float(k) for k in range(90, 111) if r.random() > r.choice((0, 0, 0.1, 0.4))]
        part = [k + 0.5 for k in range(90, 111) if k < r.randint(88, 112) and r.random() > 0.3] if r.random() < 0.5 else []
        moved = [k - 0.22 for k in whole if r.random() < 0.3] if r.random() < 0.2 else []
        lk = np.array(sorted({*whole, *part, *moved}))
        if lk.size < 3:
            continue
        cut, some = r.uniform(88, 112), r.choice((0, 1, 1, 1, -1))
        request = np.where(lk < cut, some, r.choice((some, 2)))
        other = lk if r.random() < 0.6 else lk[lk < r.uniform(90, 110)]
        ladder = Ladder(lk, r.uniform(lk[0], lk[-1]), r.choice((1.0, 1.0, None)), other, request, request[:other.size], None, np.array([r.uniform(90, 110)]) if r.random() < 0.2 else None)
        near = int(np.argmin(np.abs(lk - ladder.spot)))
        for n in (0, 2):
            if near + n >= lk.size:
                continue
            put = LegSpec(id="p", side="buy", strike=StrikeSel(method="atm_offset", unit="strikes" if n else "points", value=n))
            k, _why = SEL._listed_choice(put, 0, ladder, ladder.spot, {})
            said = A._ladder_hole(S.AtmStrike(strikes=n), float(lk[near + n]), ladder.spot, ladder, {}, None, "put")
            assert k in (None, float(lk[near + n]))
            assert bool(said) == (k is None), (lk.tolist(), ladder.spot, k, said)
            seen["taken" if k is not None else "refused"] += 1
    assert min(seen.values()) > 400, seen



# ------------------------------------------------------------------------------------------------ what is said of answers saved before
def test_a_saved_answer_that_left_such_a_day_out_is_told_so(tmp_path):
    """The same prices stored twice: without a word on which request named a strike (the day is left out, as before), and with it."""
    spot, stored = SHOWN["a half dollar far away"][:2]
    left_out = on_ladder(tmp_path / "a", spot, stored, request=lambda k: None)
    assert answer(left_out) == ("empty", [GAP])
    on_ladder(tmp_path / "b", spot, stored)
    old = {**left_out, "symbol": "SPY", "engine_version": "7.3.0"}
    for root, start in (("b", "1 of its entry moments was left out"), ("a", "May be affected: an entry left out")):
        AF.clear()
        [_version, (level, said)] = AF.corrections(old, MarketStore(tmp_path / root / "market"))
        assert level == "affected" and said.startswith(start), said
    assert AF.corrections({**old, "engine_version": "7.4.0"}, MarketStore(tmp_path / "b" / "market")) == []


@pytest.mark.parametrize("engine", ["7.2.1", "7.2.3", "7.3.0"])
def test_a_saved_trade_on_the_nearest_listed_strike_is_not_called_wrong(tmp_path, engine):
    r = on_ladder(tmp_path, *SHOWN["a strike the exchange did not list"][:2])
    AF.clear()
    said = [s for _, s in AF.corrections({**r, "symbol": "SPY", "engine_version": engine}, MarketStore(tmp_path / "market"))]
    assert answer(r)[1] == [550] and not any("gap" in s or "nearer one" in s for s in said), said
