"""V14: Blind Replay. A past session is shown up to one moment, a decision is recorded, and only then is the rest of the day sent.

What must be true, in this order: nothing about the future or the date leaves the server before the decision is on disk; a recorded decision
is never lost, changed or recorded twice; the figures are those of a plain loop written here, not the engine's own word. The three answers of a
set are in test_v14_practice_answers.py. Every price here is made up for the test and says nothing about a market.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import numpy as np
import polars as pl
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from strata import config
from strata.data.store import MarketStore
from strata.futures.store import FuturesStore

UTC, NY, LONDON, TOKYO = timezone.utc, ZoneInfo("America/New_York"), ZoneInfo("Europe/London"), ZoneInfo("Asia/Tokyo")
API, CONTRACT, TICK = "/api/practice", "NQZ2025", 0.25
AT = {"new_york": ("09:35", NY), "london": ("08:15", LONDON), "asia": ("09:15", TOKYO)}
FLAT = {"new_york": "16:00", "london": "13:00", "asia": "15:00"}
FIRST, LAST = date(2025, 10, 13), date(2025, 11, 14)  # five weeks of one contract; London has changed its clocks on 26 October, New York on 2 November


# ------------------------------------------------------------------------------------------------ the made-up store
def weekdays(first: date = FIRST, last: date = LAST) -> list[date]:
    return [first + timedelta(days=k) for k in range((last - first).days + 1) if (first + timedelta(days=k)).weekday() < 5]


def utc(clock: str, zone: ZoneInfo, d: date) -> datetime:
    """The clock time on trade date d, worked out here: a New York time from 18:00 on is the evening before."""
    hh, mm = map(int, clock.split(":"))
    back = 1 if zone is NY and hh >= 18 else 0
    return datetime(d.year, d.month, d.day, hh, mm, tzinfo=zone).astimezone(UTC) - timedelta(days=back)


def day_bars(d: date, cut: datetime | None = None, after: int = 0, step: float = 1.0) -> pl.DataFrame:
    """One trade date of one-minute bars, 18:00 the evening before to 17:00 New York time. Until `cut` they depend on the date alone; from it on
    also on `after`: two worlds with the same past and another future, at the same minutes."""
    start = utc("18:00", NY, d)
    ts = [start + timedelta(minutes=k) for k in range(23 * 60)]
    k = len(ts) if cut is None else next(i for i, t in enumerate(ts) if t >= cut)
    past, future = np.random.default_rng(d.toordinal()), np.random.default_rng([d.toordinal(), after])

    def draw(fn):
        return np.concatenate([fn(past, len(ts)).astype(np.float64)[:k], fn(future, len(ts)).astype(np.float64)[k:]])

    def ticks(lo: int, hi: int) -> np.ndarray:
        return np.rint(draw(lambda g, n: g.integers(lo, hi, n)) * step) * TICK
    c = 24_000 + 4 * (d - FIRST).days + np.cumsum(ticks(-9, 10))
    o = np.concatenate([[c[0]], c[:-1]]) + ticks(-2, 3)
    hi, lo = np.maximum(o, c) + ticks(0, 9), np.minimum(o, c) - ticks(0, 9)
    return pl.DataFrame({"ts": pl.Series(ts, dtype=pl.Datetime("us", "UTC")), "open": o, "high": hi, "low": lo, "close": c, "volume": draw(lambda g, n: g.integers(20, 900, n))})


def write(folder, frames, contract: str = CONTRACT, provider: str = "import", res: str = "1m", **more) -> None:
    root = re.match(r"[A-Z0-9]+?(?=[HMUZ]\d{4}|\.)", contract).group()
    dated = {"series_kind": "contract", "contract": contract, "adjustment": "none"} if "." not in contract else {}
    FuturesStore(MarketStore(folder / "market")).write_bars(provider, contract, res, pl.concat(frames).sort("ts"), root=root, asset_class="future", **{**dated, **more})


def world(folder, session: str = "new_york", after: int = 0, days: list[date] | None = None, **more):
    clock, zone = AT[session]
    write(folder, [day_bars(d, utc(clock, zone, d), after) for d in days or weekdays()], **more)
    return folder


def without(df: pl.DataFrame, d: date, first: str, last: str, zone: ZoneInfo = NY) -> pl.DataFrame:
    """The bars of the day without the minutes from `first` up to `last`."""
    a, b = utc(first, zone, d), utc(last, zone, d)
    return df.filter((pl.col("ts") < a) | (pl.col("ts") >= b))


@pytest.fixture
def use():
    """`use(folder)`: the server's own routes on that data folder."""
    from strata.api.practice_api import router
    from strata.practice import bars, sets
    before = config.get_settings().data_dir
    app = FastAPI()
    app.include_router(router)

    def on(folder) -> TestClient:
        config.override_settings(data_dir=folder)
        bars.forget(), sets.forget()  # what a new process knows: nothing
        return TestClient(app, raise_server_exceptions=False)
    yield on
    config.override_settings(data_dir=before)
    bars.forget(), sets.forget()


def ask(session: str = "new_york", count: int = 5, order: str = "random", repeats: bool = False, seed: str | None = "s1", **settings) -> dict:
    out = {"settings": {"symbol": "NQ", "session": session, **settings}, "count": count, "order": order, "allow_repeats": repeats}
    return out if seed is None else {**out, "seed": seed}


def start(c: TestClient, *a, **k) -> dict:
    r = c.post(f"{API}/sets", json=ask(*a, **k))
    assert r.status_code == 201, r.text
    return r.json()


def private(folder, sid: str, name: str = "set.json") -> dict:
    return json.loads((folder / "practice" / sid / name).read_text())


def decide(c: TestClient, sid: str, n: int, choice: str = "long", request: str | None = None, **more):
    return c.post(f"{API}/sets/{sid}/rounds/{n}/decision", json={"choice": choice, "request_id": request or f"q{n}", **more})


# ------------------------------------------------------------------------------------------------ 1. nothing of the future before a decision
def everything_said(c: TestClient, session: str, monkeypatch) -> list[tuple[str, int, list, bytes]]:
    """Every answer that can be had before the first decision of a set, refusals too: status, headers and raw bytes."""
    from strata.practice import library, sets
    ids = iter(f"p{k:012x}" for k in range(1, 9))
    monkeypatch.setattr(sets, "new_id", lambda: next(ids))
    monkeypatch.setattr(sets, "now", lambda: "2026-12-23T22:00:00+00:00")
    said = []

    def say(r) -> dict:
        said.append((f"{r.request.method} {r.request.url.path}", r.status_code, sorted((k.lower(), v) for k, v in r.headers.items() if k.lower() != "date"), r.content))
        return r.json()
    get, post = lambda path: say(c.get(API + path)), lambda path, body: say(c.post(API + path, json=body))  # noqa: E731
    get("/options?symbol=NQ"), get("/options?symbol=MNQ"), get("/options?symbol=ES"), get("/sets")
    for order, count in (("random", 5), ("in_a_row", 5), ("random", 20), ("in_a_row", 20)):
        post("/check", ask(session, count, order)), post("/check", ask(session, count, order, flat_at="17:30", stop_points=0.1))
    post("/check", ask(session, 5, at="12:00", warmup_minutes=30, symbol="MNQ"))
    post("/sets", ask(session, 5, stop_points=-1)), post("/sets", {"settings": 7})
    made = [post("/sets", ask(session, n, order))["id"] for n, order in ((5, "random"), (3, "in_a_row"))]
    post("/sets", ask(session, 20)), post("/check", ask(session, 20))  # eight dates wait: too few are sure to be free
    for sid in (*made, "p" + "f" * 12, "nonsense"):
        get(f"/sets/{sid}"), get(f"/sets/{sid}/rounds/1"), get(f"/sets/{sid}/rounds/2"), get(f"/sets/{sid}/rounds/99"), get(f"/sets/{sid}/rounds/1")
        get(f"/sets/{sid}/review"), post(f"/sets/{sid}/account", {"rules": {"starting_balance": 50000}, "size": 1})
        post(f"/sets/{sid}/rounds/1/decision", {"choice": "up", "request_id": "x"}), post(f"/sets/{sid}/rounds/1/decision", {"choice": "long", "confidence": 9, "request_id": "x"})
        post(f"/sets/{sid}/rounds/2/decision", {"choice": "long", "request_id": "x"}), post(f"/sets/{sid}/rounds/1/note", {"note": "too early"})
    get("/options?symbol=NQ"), get("/sets"), post("/check", ask(session, 5))
    said.append(("library", 0, [], json.dumps(library.entries()).encode()))
    return said


@pytest.mark.parametrize("session", ["new_york", "london", "asia"])
def test_no_answer_before_a_decision_depends_on_a_price_after_it(session, use, tmp_path, monkeypatch):
    first = everything_said(use(world(tmp_path / "a", session, 1)), session, monkeypatch)
    second_client = use(world(tmp_path / "b", session, 2))
    second = everything_said(second_client, session, monkeypatch)
    assert len(first) == len(second) > 60
    for one, two in zip(first, second):
        assert one == two, one[0]
    shown = [json.loads(b) for path, status, _, b in first if status == 200 and path.endswith("/rounds/1")]
    assert shown and all(r["state"] == "deciding" and r["bars"][-1][0] == -1 for r in shown)  # the round itself was among them
    # the test can only catch a leak if the two futures really differ: they do, in both sides of the first round
    results = []
    for name in ("a", "b"):
        c = use(tmp_path / name)
        r = decide(c, "p000000000001", 1, "long").json()
        results.append((r["date"], r["long"]["net"], r["short"]["net"], [b for b in r["bars"] if b[0] >= 0]))
        assert [b for b in r["bars"] if b[0] < 0] == shown[0]["bars"]  # and what was shown is what the day then holds
    assert results[0][0] == results[1][0] and results[0][3] != results[1][3] and results[0][1:3] != results[1][1:3]


def test_which_dates_wait_in_another_set_changes_no_answer(use, tmp_path):
    """Two unfinished sets never share a date (the end of one would tell the future of the other), and that a date is passed over must not say which. Some of these days
    fit New York and not London, others New York in the morning and not at one o'clock: every count that knew the waiting ones would differ between the three draws."""
    answers, days = [], weekdays()
    for seed in ("s1", "s2", "s3"):
        folder = tmp_path / seed
        write(folder, [without(day_bars(d), d, "08:00", "08:30", LONDON) if k % 6 == 0 else without(day_bars(d), d, "13:00", "13:30") if k % 3 == 1 else day_bars(d) for k, d in enumerate(days)])
        c = use(folder)
        sid = start(c, count=8, seed=seed)["id"]
        waiting = set(private(folder, sid)["dates"])
        assert c.get(f"{API}/sets/{sid}/rounds/1").status_code == 200  # one of them has been looked at
        said = [c.post(f"{API}/check", json=ask(s, n, o, at=at)).content for s, at in (("new_york", "09:35"), ("new_york", "13:00"), ("london", "08:15"))
                for n, o in ((5, "random"), (12, "random"), (17, "random"), (18, "random"), (2, "in_a_row"), (3, "in_a_row"), (10, "in_a_row"))]
        said += [c.post(f"{API}/sets", json=ask(count=n, order=o)).content for n, o in ((18, "random"), (10, "in_a_row"))]
        answers.append(said)
        for count, order in ((2, "in_a_row"), (9, "random")):
            other = start(c, "london", count, order)
            assert not waiting & set(private(folder, other["id"])["dates"])
            waiting |= set(private(folder, other["id"])["dates"])
    assert answers[0] == answers[1] == answers[2]
    assert json.loads(answers[0][0])["dates"]["waiting"] == 8 and {json.loads(a)["detail"]["kind"] for a in answers[0][-2:]} == {"not_enough"}


ROUND = {"n", "of", "state", "symbol", "name", "session", "session_name", "zone_name", "at", "bar_minutes", "tick", "point_value", "contracts", "stop_points", "target_points",
         "flat_at", "minutes_to_flat", "money", "bars", "price"}
SET = {"id", "created", "title", "symbol", "name", "session", "session_name", "zone_name", "settings", "count", "order", "allow_repeats", "state", "current", "rounds", "money", "series_words"}


def test_an_open_round_says_only_what_is_on_these_lists(use, tmp_path):
    """Whoever adds a field to an open round or to a set that goes on has to put it on the list above, and think about it first."""
    c = use(world(tmp_path))
    sid = start(c, count=10, seed="a")["id"]
    first = {decide(c, sid, n, "skip").json()["date"] for n in range(1, 11)}
    sid, repeated = start(c, count=10, repeats=True, seed="b")["id"], []
    for n in range(1, 11):
        shown, whole = c.get(f"{API}/sets/{sid}/rounds/{n}").json(), c.get(f"{API}/sets/{sid}").json()
        assert set(shown) == ROUND and set(whole) == SET and {len(b) for b in shown["bars"]} == {6}
        r = decide(c, sid, n, "skip").json()
        assert r["repeat"] == (r["date"] in first)  # told with the day, not before
        repeated.append(r["repeat"])
    assert set(repeated) == {True, False}


def test_prices_that_change_after_the_draw_are_told_only_with_the_day(use, tmp_path):
    c = use(world(tmp_path, after=1))
    path = f"{API}/sets/{start(c)['id']}/rounds/1"
    before = c.get(path).content
    world(tmp_path, after=2)  # the same minutes are stored again with another rest of the day
    assert c.get(path).content == before
    first = c.post(path + "/decision", json={"choice": "long", "request_id": "x"}).json()
    assert "changed after the set was drawn" in first["prices_changed"] and first["status"] == "settled"
    world(tmp_path, after=3)
    later = c.get(path).json()
    assert later["long"] == first["long"] and later["bars"] != first["bars"] and "result stays as it was" in later["prices_changed"]


# ------------------------------------------------------------------------------------------------ 2. nothing names the date before a decision
def forms(d: date) -> list[str]:
    """The ways a date is written, as patterns."""
    m, b = d.strftime("%B"), d.strftime("%b")
    return [d.isoformat(), d.strftime("%Y%m%d"), d.strftime("%d.%m.%Y"), d.strftime("%m/%d/%Y"), rf"\b{d.day}(st|nd|rd|th)? ({m}|{b})\b", rf"\b({m}|{b}) {d.day}\b",
            rf"\b{d.strftime('%A')}\b", rf"\b{d.strftime('%a')}\b"]


def names_nothing(raw: str, meta: dict, months: bool = False) -> None:
    """No drawn date, contract, seed or hash of the set in these bytes, and no number that is a moment of the stored history."""
    for d in map(date.fromisoformat, meta["dates"]):
        for pattern in forms(d):
            assert not re.search(pattern, raw), f"{pattern} in {raw[:300]}"
    secret = [meta["seed"], str(meta["coin_seed"]), *meta["hashes"].values(), CONTRACT, "Z2025", "Z25", "NQZ"]
    assert not [x for x in secret if x and x in raw]
    if not months:  # the settings page says from which month to which prices are stored; nothing else names a month
        assert not re.search(r"\b(October|November|Oct|Nov|2025)\b", raw)
    lo, hi = datetime(2025, 10, 12, tzinfo=UTC).timestamp(), datetime(2025, 11, 15, tzinfo=UTC).timestamp()
    for number in map(float, re.findall(r"(?<![\w.])\d{9,}(?:\.\d+)?", raw)):
        assert not any(lo <= number / scale <= hi for scale in (1, 1e3, 1e6, 1e9)), number


@pytest.mark.parametrize("session", ["new_york", "london", "asia"])
def test_no_answer_and_no_log_line_before_a_decision_names_the_date(session, use, tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    said = everything_said(use(world(tmp_path, session)), session, monkeypatch)
    metas = [private(tmp_path, f"p{k:012x}") for k in (1, 2)]
    assert [len(m["dates"]) for m in metas] == [5, 3]
    for path, _, headers, body in said:
        for meta in metas:
            names_nothing(body.decode() + json.dumps(headers), meta, months=path.endswith("/options"))
    for name in (p.name for p in (tmp_path / "practice").rglob("*")):
        assert not re.search(r"2025|NQ|10-|11-", name)
    log = " ".join(r.getMessage() + str(r.exc_text or "") for r in caplog.records)
    for meta in metas:
        names_nothing(log, meta)


def test_a_fault_never_carries_the_date_out(use, tmp_path, monkeypatch, caplog):
    """The prices are gone, or something breaks with the date in its message: the answer and the log say so without it."""
    caplog.set_level(logging.DEBUG)
    from strata.practice import bars, sets
    c = use(world(tmp_path))
    sid = start(c)["id"]
    meta = private(tmp_path, sid)

    def broken(*a, **k):
        raise RuntimeError(f"no bars of {CONTRACT} on {meta['dates'][0]}, seed {meta['seed']}")
    said = []
    with monkeypatch.context() as m:
        m.setattr(bars, "days", broken)
        said += [c.get(f"{API}/sets/{sid}/rounds/1"), decide(c, sid, 1), c.post(f"{API}/sets", json=ask())]
        assert [r.status_code for r in said] == [500, 500, 500]
    with monkeypatch.context() as m:
        m.setattr(sets, "journal", broken)
        said.append(c.get(f"{API}/sets"))
    os.rename(tmp_path / "market" / "datasets", tmp_path / "market" / "gone")
    bars.forget()
    said += [c.get(f"{API}/sets/{sid}/rounds/1"), decide(c, sid, 1), c.get(f"{API}/options?symbol=NQ"), c.post(f"{API}/check", json=ask()), c.get(f"{API}/sets/{sid}")]
    assert [r.status_code for r in said[4:]] == [409, 409, 200, 200, 200]
    assert not list((tmp_path / "practice" / sid).glob("decision-*"))  # a round that cannot be shown is not decided either
    for r in said:
        names_nothing(r.text + json.dumps(dict(r.headers)), meta)
    names_nothing(" ".join(r.getMessage() + str(r.exc_text or "") for r in caplog.records), meta)


# ------------------------------------------------------------------------------------------------ 3. a decision is recorded once and never lost
def test_a_decision_is_on_the_disk_before_its_result_exists(use, tmp_path, monkeypatch):
    from strata.practice import outcome
    c = use(world(tmp_path))
    sid = start(c)["id"]
    folder, found = tmp_path / "practice" / sid, []
    price = c.get(f"{API}/sets/{sid}/rounds/1").json()["price"]

    def broken(*a, **k):
        found.append(sorted(p.name for p in folder.iterdir()))
        raise RuntimeError("the calculation breaks")
    with monkeypatch.context() as m:
        m.setattr(outcome, "calculate", broken)
        r = decide(c, sid, 1, "short", thesis="  looks heavy ", confidence=4)
        assert c.get(f"{API}/sets").json()["sets"][0]["no_result"] == 1
    assert r.status_code == 200 and found[0] == ["decision-1.json", "set.json", "shown-1.json"]
    told = r.json()
    assert (told["status"], told["trade"], told["long"]) == ("no_result", None, None) and "Your decision is recorded" in told["words"]
    kept = private(tmp_path, sid, "decision-1.json")
    assert {k: kept[k] for k in ("choice", "thesis", "confidence", "price", "request_id")} == {"choice": "short", "thesis": "looks heavy", "confidence": 4, "price": price, "request_id": "q1"}
    after = use(tmp_path).get(f"{API}/sets/{sid}/rounds/1").json()  # the server is started again: the round is decided, and its result is calculated now
    assert after["status"] == "settled" and after["trade"]["side"] == "short" and after["decision"] == told["decision"] and (folder / "outcome-1.json").exists()


def test_a_second_press_changes_nothing_and_another_choice_is_refused(use, tmp_path):
    c = use(world(tmp_path))
    sid = start(c)["id"]
    path, file = f"{API}/sets/{sid}/rounds/1", tmp_path / "practice" / sid / "decision-1.json"
    first = decide(c, sid, 1, "long", "a", thesis="up").json()
    assert first.pop("already") is False
    before = (file.read_bytes(), file.stat().st_mtime_ns, file.stat().st_ino)
    for choice, request, thesis, status in (("long", "a", "up", 200), ("long", "b", "another reason", 200), ("short", "c", "up", 409), ("skip", "a", "up", 409)):
        r = decide(c, sid, 1, choice, request, thesis=thesis)
        assert r.status_code == status and (file.read_bytes(), file.stat().st_mtime_ns, file.stat().st_ino) == before
        if status == 200:
            assert r.json().pop("already") is True and {k: v for k, v in r.json().items() if k != "already"} == first == c.get(path).json()
        else:
            assert r.json()["detail"]["kind"] == "already_decided" and r.json()["detail"]["decision"] == first["decision"]
    ahead = decide(c, sid, 3)
    assert ahead.status_code == 409 and ahead.json()["detail"]["kind"] == "not_yet" and not list(file.parent.glob("*-3.json"))
    assert {getattr(c, m)(path + "/decision").status_code for m in ("put", "patch", "delete", "get")} == {405}
    assert decide(c, sid, 2, "skip").json()["n"] == 2 and c.get(f"{API}/sets/{sid}").json()["current"] == 3


def test_twenty_decisions_at_once_record_one(use, tmp_path):
    c = use(world(tmp_path))
    sid, gate = start(c)["id"], threading.Barrier(20)
    choices = [("long", "short", "skip")[k % 3] for k in range(20)]

    def post(k):
        gate.wait()
        return decide(c, sid, 1, choices[k], f"r{k}")
    with ThreadPoolExecutor(20) as pool:
        got = list(pool.map(post, range(20)))
    kept = private(tmp_path, sid, "decision-1.json")
    assert [r.status_code for r in got] == [200 if x == kept["choice"] else 409 for x in choices]
    assert [k for k, r in enumerate(got) if r.status_code == 200 and not r.json()["already"]] == [int(kept["request_id"][1:])]
    assert sorted(p.name for p in (tmp_path / "practice" / sid).iterdir()) == ["decision-1.json", "outcome-1.json", "set.json", "shown-1.json"]
    whole = c.get(f"{API}/sets/{sid}").json()
    assert whole["current"] == 2 and [r["choice"] for r in whole["rounds"]] == [kept["choice"]]


def test_a_restart_in_every_state_goes_on_where_it_was(use, tmp_path):
    c = use(world(tmp_path))
    sid = start(c, count=3)["id"]
    folder = tmp_path / "practice" / sid

    def restart(c) -> TestClient:
        paths = ("/sets", f"/sets/{sid}", *(f"/sets/{sid}/rounds/{n}" for n in (1, 2, 3)), "/options")
        before = [c.get(API + p).content for p in paths]
        c = use(tmp_path)
        assert [c.get(API + p).content for p in paths] == before
        return c
    c = restart(c)  # drawn, and its first round looked at
    decide(c, sid, 1, "long")
    c = restart(c)  # one decided
    whole = c.get(f"{API}/sets/{sid}/rounds/1").content
    (folder / "outcome-1.json").unlink()  # the machine stopped between the decision and its result
    (folder / ".decision-2.json.0a1b2c.tmp").write_text('{"choice": "lo')  # and in the middle of writing the next one
    (tmp_path / "practice" / "p00000000000a").mkdir()  # and once while a set was being made
    c = restart(use(tmp_path))
    assert c.get(f"{API}/sets/{sid}/rounds/1").content == whole and len(c.get(f"{API}/sets").json()["sets"]) == 1
    decide(c, sid, 2, "skip")
    c = restart(c)
    other = start(c, count=2, seed="s2")["id"]
    decide(c, other, 1, "short"), c.get(f"{API}/sets/{other}/rounds/2")
    assert c.post(f"{API}/sets/{other}/stop").json() == c.post(f"{API}/sets/{other}/stop").json() == c.get(f"{API}/sets/{other}").json()
    decide(c, sid, 3, "long")
    c = restart(c)  # one finished and one ended early
    assert [(r["state"], r["decided"]) for r in c.get(f"{API}/sets").json()["sets"]] == [("stopped", 1), ("finished", 3)]
    ended = c.get(f"{API}/sets/{other}/rounds/2").json()["detail"]
    assert ended["kind"] == "stopped" == decide(c, other, 2).json()["detail"]["kind"]
    assert c.get(f"{API}/sets/{other}").json()["drawn"]["seed"] is None and c.get(f"{API}/sets/{sid}").json()["drawn"]["seed"] == "s1"
    meta, text = private(tmp_path, other), c.get(f"{API}/sets/{other}").text
    names_nothing(text.replace(meta["dates"][0], ""), {**meta, "dates": meta["dates"][1:]}, months=True)


def test_a_set_that_is_ended_while_a_decision_is_on_its_way_takes_none(use, tmp_path, monkeypatch):
    """A date is free again once its set has ended, and a new set may hold it by then: what the late decision would tell is the future of that one."""
    from strata.practice import sets
    c = use(world(tmp_path, days=weekdays()[:5]))
    sid, real, others = start(c)["id"], sets._deciding, []

    def meanwhile(k, n):
        out = real(k, n)
        if k.id == sid:
            assert c.post(f"{API}/sets/{sid}/stop").status_code == 200
            others.append(start(c, repeats=True)["id"])
        return out
    monkeypatch.setattr(sets, "_deciding", meanwhile)
    r = decide(c, sid, 1)
    assert (r.status_code, r.json()["detail"]["kind"]) == (409, "stopped") and not list((tmp_path / "practice" / sid).glob("decision-*"))
    assert private(tmp_path, others[0])["dates"] == private(tmp_path, sid)["dates"] and c.get(f"{API}/sets/{others[0]}").json()["current"] == 1
    names_nothing(r.text, private(tmp_path, sid))


def test_nothing_is_told_when_the_disk_does_not_take_it(use, tmp_path, monkeypatch):
    from strata.practice import keep
    c = use(world(tmp_path))
    sid = start(c)["id"]
    decide(c, sid, 1)
    c.get(f"{API}/sets/{sid}/rounds/2")

    def full(*a, **k):
        raise OSError(28, "No space left on device")
    with monkeypatch.context() as m:
        m.setattr(keep, "_temporary", full)
        said = [decide(c, sid, 2), c.post(f"{API}/sets", json=ask(seed="s2")), c.post(f"{API}/sets/{sid}/stop"), c.post(f"{API}/sets/{sid}/rounds/1/note", json={"note": "x"})]
        assert [(r.status_code, r.json()["detail"]["kind"]) for r in said] == [(500, "not_saved")] * 4
        assert c.get(f"{API}/sets/{sid}/rounds/2").json()["state"] == "deciding" and c.get(f"{API}/sets/{sid}").json()["current"] == 2
    assert decide(c, sid, 2, "short").json()["already"] is False and len(c.get(f"{API}/sets").json()["sets"]) == 1
    c = use(world(tmp_path / "other", days=weekdays()[:5]))
    lock = tmp_path / "other" / "practice" / ".sets.lock"
    lock.mkdir(parents=True)  # something else stands where the lock file goes
    r = c.post(f"{API}/sets", json=ask())
    lock.rmdir()
    assert (r.status_code, r.json()["detail"]["kind"]) == (500, "not_saved") and start(c)["current"] == 1


def test_a_note_is_dated_and_never_touches_the_thesis(use, tmp_path):
    c = use(world(tmp_path))
    sid = start(c)["id"]
    path = f"{API}/sets/{sid}/rounds/1/note"
    assert c.post(path, json={"note": "too early"}).json()["detail"]["kind"] == "not_yet"
    decide(c, sid, 1, thesis="up")
    before = (tmp_path / "practice" / sid / "decision-1.json").read_bytes()
    assert c.post(path, json={"note": " the open was the high "}).json()["note"]["note"] == "the open was the high"
    r = c.post(path, json={"note": "I was early"}).json()
    assert r["note"]["note"] == "I was early" and r["decision"]["thesis"] == "up" and datetime.fromisoformat(r["note"]["at"])
    assert [x["note"] for x in private(tmp_path, sid, "note-1.json")["notes"]] == ["the open was the high", "I was early"]
    assert (tmp_path / "practice" / sid / "decision-1.json").read_bytes() == before
    assert c.post(path, json={"note": "x" * 4001}).status_code == 422 and c.post(path, json={"text": "x"}).status_code == 422


# ------------------------------------------------------------------------------------------------ 4. both sides against a plain loop
def rows_of(df: pl.DataFrame) -> list[tuple]:
    return list(df.select("ts", "open", "high", "low", "close", "volume").iter_rows())


def in_fives(rows: list[tuple]) -> list[tuple]:
    out: dict[datetime, list] = {}
    for t, o, h, l, c, v in rows:  # noqa: E741
        k = t - timedelta(minutes=t.minute % 5)
        b = out.setdefault(k, [k, o, h, l, c, 0])
        b[2], b[3], b[4], b[5] = max(b[2], h), min(b[3], l), c, b[5] + v
    return [tuple(b) for b in out.values()]


def by_hand(rows, finer, at, flat, side, stop, target, q, fee, slip, value) -> dict:
    """One side of one day, bar by bar, as a reader would do it with a pencil."""
    up, size = (1 if side == "long" else -1), rows[1][0] - rows[0][0]
    rows = [r for r in rows if r[0] >= at]
    start_, fill = rows[0][1], rows[0][1] + up * slip * TICK
    s, g = fill - up * stop, fill + up * target

    def reached(o, h, l):  # noqa: E741
        if up * (o - s) <= 0:
            return o, "stop"  # it opens at the stop or beyond it: no better price than the open
        if up * (o - g) >= 0:
            return o, "target"
        worst, best = (l, h) if up > 0 else (h, l)
        at_stop, at_target = up * (worst - s) <= 0, up * (best - g) >= 0
        return "both" if at_stop and at_target else (s, "stop") if at_stop else (g, "target") if at_target else None

    marks = []

    def mark(end, h, l, c) -> None:  # noqa: E741 - open at the bar's end: its worst and best price, one commission paid
        marks.append((end, *(up * (x - fill) * value * q - fee * q for x in ((l, h) if up > 0 else (h, l))), up * (c - fill) * value * q - fee * q))

    def worth(price, reason, end, h, l) -> dict:  # noqa: E741
        slipped = 0 if reason == "target" else slip * TICK
        gross, fees, lost = up * (price - start_) * value * q, 2 * fee * q, (slip * TICK + slipped) * value * q
        out, (worst, best) = up * (price - up * slipped - fill), (max(l, s), min(h, g)) if up > 0 else (min(h, s), max(l, g))  # no further than its stop and its target
        last = (end, *(x * value * q - fees for x in (min(up * (worst - fill), out), max(up * (best - fill), out))), gross - fees - lost)
        return {"marks": [*marks, last], "entry": fill, "stop": s, "target": g, "exit": price - up * slipped, "minute": int((end - at) / timedelta(minutes=1)), "reason": reason,
                "points": up * (price - up * slipped - fill), "gross": gross, "commission": fees, "slippage": lost, "net": gross - fees - lost, "ambiguous": False, "gap": price not in (s, g) and reason != "flat_time"}
    for k, (t, o, h, l, c, _) in enumerate(rows):  # noqa: E741
        end, got = t + size, reached(o, h, l)
        if got == "both" and finer:
            got = next((x for x in (reached(*r[1:4]) for r in finer if t <= r[0] < end) if x), None)
        if got == "both":
            return {**worth(s, "stop", end, h, l), "ambiguous": True, "other": worth(g, "target", end, h, l)}
        if got:
            return worth(*got, end, h, l)
        if end <= flat and (k + 1 == len(rows) or rows[k + 1][0] + size > flat):
            return worth(c, "flat_time", end, h, l)
        mark(end, h, l, c)
    raise AssertionError("the trade never ends")


def lively(d: date, k: int) -> pl.DataFrame:
    """Days of five kinds: plain, a jump up, a jump down, one bar that reaches far both ways, and a quiet one that ends three minutes before four o'clock."""
    at, kind = utc("09:35", NY, d), k % 5
    df = day_bars(d, step=0.25 if kind == 4 else 1.0)
    if kind in (1, 2):
        jump = pl.when(pl.col("ts") >= at + timedelta(minutes=20)).then(60.0 if kind == 1 else -60.0).otherwise(0.0)
        df = df.with_columns([(pl.col(c) + jump).alias(c) for c in ("open", "high", "low", "close")])
    if kind == 3:
        wide = pl.col("ts") == at + timedelta(minutes=17)
        df = df.with_columns(pl.when(wide).then(pl.col("high") + 70).otherwise(pl.col("high")).alias("high"), pl.when(wide).then(pl.col("low") - 70).otherwise(pl.col("low")).alias("low"))
    return without(df, d, "15:57", "16:20") if kind == 4 else df


CASES = [  # symbol, bar minutes, stop, target, contracts, commission, ticks, dollars a point
    ("NQ", 1, 20, 40, 1, None, None, 20.0), ("NQ", 1, 5.25, 3, 3, 1.1, 2, 20.0), ("MNQ", 5, 12, 12, 2, 0, 0, 2.0), ("NQ", 5, 60, 6.5, 1, 4.5, 3, 20.0)]


@pytest.mark.parametrize("case", CASES)
def test_both_sides_of_many_days_equal_a_plain_loop(case, use, tmp_path):
    symbol, size, stop, target, q, fee, slip, value = case
    days = {str(d): lively(d, k) for k, d in enumerate(weekdays()[:20])}
    write(tmp_path, list(days.values()))
    c = use(tmp_path)
    sid = start(c, count=20, symbol=symbol, bar_minutes=size, stop_points=stop, target_points=target, contracts=q, commission_per_side=fee, slippage_ticks=slip)["id"]
    fee, slip, seen = 2.25 if fee is None else fee, 1 if slip is None else slip, set()
    for n in range(1, 21):
        r = decide(c, sid, n, ("long", "short")[n % 2]).json()
        d, minutes = date.fromisoformat(r["date"]), rows_of(days[r["date"]])
        rows, at, flat = in_fives(minutes) if size == 5 else minutes, utc("09:35", NY, d), utc("16:00", NY, d)
        drawn = [[int((t - at) / timedelta(minutes=1)), *rest] for t, *rest in rows if at - timedelta(minutes=90) <= t and t + timedelta(minutes=size) <= flat + timedelta(minutes=30)]
        assert r["bars"] == drawn and r["moment"] == at.astimezone(NY).isoformat() and r["weekday"] == d.strftime("%A") and r["contract"] == CONTRACT
        for side in ("long", "short"):
            mine, got = by_hand(rows, minutes if size == 5 else None, at, flat, side, stop, target, q, fee, slip, value), r[side]
            told = {"entry": got["entry"]["price"], "stop": got["stop"], "target": got["target"], "exit": got["exit"]["price"], "minute": got["exit"]["minute"], "reason": got["exit"]["reason"],
                    **{k: got[k] for k in ("points", "gross", "commission", "slippage", "net", "ambiguous")}}
            assert told == {k: pytest.approx(v) if isinstance(v, float) else v for k, v in mine.items() if k in told}, (r["date"], side)
            assert (got["entry"]["minute"], got["decisive"]) == (0, {"minute": mine["minute"] - size, "what": "both" if mine["ambiguous"] else mine["reason"]})
            assert datetime.fromisoformat(got["exit"]["time"]) == at + timedelta(minutes=mine["minute"])
            if mine["ambiguous"]:
                other = got["other_order"]
                assert (other["exit"]["price"], other["net"], other["exit"]["reason"]) == (pytest.approx(mine["other"]["exit"]), pytest.approx(mine["other"]["net"]), "target")
            else:
                assert got["other_order"] is None
            seen |= {mine["reason"], *(["gap " + mine["reason"]] if mine["gap"] else []), *(["both"] if mine["ambiguous"] else [])}
        assert r["trade"] == r[r["decision"]["choice"]] and r["status"] == ("order_unknown" if r["trade"]["ambiguous"] else "settled")
    if case is CASES[0]:
        assert seen == {"stop", "target", "flat_time", "gap stop", "gap target", "both"}  # every way a day can end was among them
    if size == 5:
        assert len(seen) > 1


# ------------------------------------------------------------------------------------------------ 5. which days can be practised
def test_prices_never_change_which_days_can_be_practised_and_every_other_day_says_why(use, tmp_path):
    days = weekdays()
    cuts = {0: ("13:00", "17:00", "half_day_or_early_end"), 1: ("15:54", "17:00", "half_day_or_early_end"), 2: ("15:56", "17:00", None), 3: ("09:35", "09:36", "no_bar_at_the_time"),
            4: ("09:34", "09:35", "missing_bars_before"), 5: ("08:10", "08:29", "missing_bars_before"), 6: ("08:10", "08:28", None), 7: ("11:00", "11:39", "missing_bars_after"),
            8: ("11:00", "11:38", None), 9: ("15:50", "16:20", "missing_bars_after"), 10: ("08:00", "17:00", "half_day_or_early_end"), 11: ("18:00", "09:35", "missing_bars_before")}
    told = []
    for name in ("a", "b"):
        frames = [day_bars(d, utc("18:00", NY, d), 7 if name == "b" else 0) for d in days]  # every price of the second store is another one
        write(tmp_path / name, [without(f, d, *cuts[k][:2]) if k in cuts else f for k, (d, f) in enumerate(zip(days, frames))])
        c = use(tmp_path / name)
        meta = private(tmp_path / name, start(c)["id"])
        assert dict(meta["left_out"]) == {str(days[k]): why for k, (_, _, why) in cuts.items() if why}
        assert [d for d, _ in meta["eligible"]] == [str(d) for k, d in enumerate(days) if k not in cuts or cuts[k][2] is None]
        told.append({k: meta[k] for k in ("eligible", "left_out", "dates", "pool")})
        counts = c.post(f"{API}/check", json=ask()).json()["dates"]
        assert (counts["stored"], counts["eligible"], counts["unseen"]) == (25, 16, 16)
        assert {x["reason"]: x["count"] for x in counts["left_out"]} == {"half_day_or_early_end": 3, "missing_bars_before": 3, "missing_bars_after": 2, "no_bar_at_the_time": 1}
        assert all(x["words"].endswith(".") for x in counts["left_out"])
    assert told[0] == told[1]


@pytest.mark.parametrize("session, clock, flat, warmup", [("asia", "09:15", "15:00", 60), ("london", "08:15", "13:00", 60), ("new_york", "09:35", "16:00", 90)])
def test_a_round_is_the_right_hours_of_the_right_date_in_every_session(session, clock, flat, warmup, use, tmp_path):
    """Asia begins the evening before; in the last week of October London is four hours from New York, not five."""
    days = {str(d): day_bars(d) for d in weekdays(date(2025, 10, 23), date(2025, 11, 5))}
    write(tmp_path, list(days.values()))
    c = use(tmp_path)
    sid, zone, hours = start(c, session, 10)["id"], AT[session][1], set()
    for n in range(1, 11):
        before = c.get(f"{API}/sets/{sid}/rounds/{n}").json()
        r = decide(c, sid, n).json()
        d = date.fromisoformat(r["date"])
        at, ends = (datetime(d.year, d.month, d.day, *map(int, x.split(":")), tzinfo=zone) for x in (clock, flat))
        mine = [[int((t - at) / timedelta(minutes=1)), *rest] for t, *rest in rows_of(days[r["date"]]) if at - timedelta(minutes=warmup) <= t < ends + timedelta(minutes=30)]
        assert r["bars"] == mine and before["bars"] == mine[:warmup] and before["price"] == mine[warmup - 1][4] == r["decision"]["price"]
        assert r["moment"] == at.isoformat() and before["minutes_to_flat"] == (ends - at) / timedelta(minutes=1)
        hours.add((at.replace(tzinfo=None) - at.astimezone(NY).replace(tzinfo=None)) / timedelta(hours=1))
    assert hours == {"asia": {13, 14}, "london": {4, 5}, "new_york": {0}}[session]


def test_a_flat_time_outside_the_day_in_some_weeks_leaves_those_days_out(use, tmp_path):
    c = use(world(tmp_path, days=weekdays(date(2025, 10, 23), date(2025, 11, 5))))
    meta = private(tmp_path, start(c, "london", at="15:00", flat_at="21:30")["id"])  # 16:30 in New York, but 17:30 while the two are four hours apart
    assert dict(meta["left_out"]) == {str(d): "clocks_apart" for d in weekdays(date(2025, 10, 27), date(2025, 10, 31))}
    early = c.post(f"{API}/check", json=ask("asia", 1, at="07:30", warmup_minutes=30)).json()  # 18:30 the evening before in summer, 17:30 (the market rests) in winter
    assert early["longest_warmup"] == 30 and early["dates"]["left_out"] == [{"reason": "no_bar_at_the_time", "words": "No price is stored at the decision time.", "count": 3}]


def test_a_day_that_is_not_over_is_not_offered(use, tmp_path, monkeypatch):
    from strata.practice import sets
    c = use(world(tmp_path))
    for clock, left in (("2025-11-14T21:59:00+00:00", [("not_over", 1)]), ("2025-11-14T22:00:00+00:00", [])):  # the last stored day ends at 17:00 in New York
        monkeypatch.setattr(sets, "now", lambda: clock)
        assert [(x["reason"], x["count"]) for x in c.post(f"{API}/check", json=ask()).json()["dates"]["left_out"]] == left


def test_two_contracts_are_read_one_after_the_other_and_never_in_one_day(use, tmp_path):
    from strata.practice import bars
    days = weekdays(date(2025, 12, 3), date(2025, 12, 17))
    old, new = {str(d): day_bars(d) for d in days}, {str(d): day_bars(d, utc("18:00", NY, d), 5) for d in days}
    write(tmp_path, list(old.values())), write(tmp_path, list(new.values()), "NQH2026")
    c = use(tmp_path)
    r = start(c, count=len(days))
    assert "2 contracts, one after the other" in r["series_words"]
    names_nothing(json.dumps(r) + c.get(f"{API}/sets/{r['id']}/rounds/1").text, private(tmp_path, r["id"]))
    for n in range(1, len(days) + 1):
        got = decide(c, r["id"], n).json()
        rolled = got["date"] >= "2025-12-11"  # eight days before the third Friday of December
        assert got["contract"] == ("NQH2026" if rolled else CONTRACT)
        assert got["bars"][0][1:5] == list((new if rolled else old)[got["date"]].filter(pl.col("ts") == utc("08:05", NY, date.fromisoformat(got["date"]))).select("open", "high", "low", "close").row(0))
    ts, minute = np.arange(0, 200) * bars.MINUTE, bars.MINUTE  # only a declared roll can fall inside a day: then the day is left out
    one, two = np.zeros(200, int), np.repeat([0, 1], [150, 50])
    assert [bars._why(ts, x, 90 * minute, 180 * minute, -1, 300 * minute, 60 * minute, minute) for x in (one, two)] == [None, "two_contracts"]


def test_made_up_prices_are_refused_and_an_import_says_what_it_is(use, tmp_path):
    c = use(world(tmp_path, synthetic=True))
    o, r = c.get(f"{API}/options?symbol=NQ").json(), c.post(f"{API}/sets", json=ask())
    assert o["available"] is False and "made-up prices" in o["why_not"] and o["symbols"] == []
    assert r.status_code == 422 and [p["field"] for p in r.json()["detail"]["problems"]] == ["symbol"] and "made-up prices" in r.json()["detail"]["message"]
    write(tmp_path, [day_bars(d) for d in weekdays()[5:20]], "NQ.c", provider="cnbc")
    o = c.get(f"{API}/options").json()  # real prices beside the made-up ones: only those are read
    assert o["available"] and [(s["symbol"], s["bar_sizes"]) for s in o["symbols"]] == [("NQ", [1, 5]), ("MNQ", [1, 5])] and "ready-made continuous history" in o["symbols"][0]["series_words"]
    assert (o["symbols"][0]["first_month"], o["symbols"][0]["last_month"]) == ("October 2025", "November 2025")
    assert c.post(f"{API}/check", json=ask()).json()["dates"]["stored"] == 15 and len(private(tmp_path, start(c)["id"])["eligible"]) == 15


def test_prices_that_cannot_be_read_take_nothing_else_away(use, tmp_path):
    """A contract loaded before it is the one mostly traded is read by nobody yet: its symbol says so, and the others go on. Made-up prices hide no real ones, wherever they came from."""
    few = weekdays()[:8]
    write(tmp_path / "a", [day_bars(d) for d in few], "NQH2026"), write(tmp_path / "a", [day_bars(d) for d in few], "ESZ2025")
    c = use(tmp_path / "a")
    o = c.get(f"{API}/options?symbol=NQ").json()
    assert o["available"] is False and "before their contract was the one mostly traded" in o["why_not"] and [s["symbol"] for s in o["symbols"]] == ["ES", "MES"]
    assert [p["field"] for p in c.post(f"{API}/check", json=ask()).json()["problems"]] == ["symbol"] and start(c, symbol="ES")["symbol"] == "ES"
    write(tmp_path / "a", [day_bars(d) for d in few[:5]], "NQ.c", provider="cnbc")
    c = use(tmp_path / "a")
    assert "ready-made" in c.get(f"{API}/options?symbol=NQ").json()["symbols"][0]["series_words"] and c.post(f"{API}/check", json=ask()).json()["dates"]["stored"] == 5
    write(tmp_path / "b", [day_bars(d) for d in weekdays()], "NQ.c", synthetic=True), write(tmp_path / "b", [day_bars(d) for d in few])
    c = use(tmp_path / "b")
    assert "of one contract, imported by you" in c.get(f"{API}/options?symbol=NQ").json()["symbols"][0]["series_words"] and c.post(f"{API}/check", json=ask()).json()["dates"]["stored"] == 8


@pytest.mark.parametrize("adjustment, words", [("difference", "moved up or down to join the contracts"), ("ratio", "only about right"), ("none", None), ("unknown", None)])
def test_a_history_whose_older_prices_were_changed_says_so(adjustment, words, use, tmp_path):
    write(tmp_path, [day_bars(d) for d in weekdays()[:6]], "NQ.c", adjustment=adjustment)
    c = use(tmp_path)
    said = {c.get(f"{API}/options").json()["symbols"][0]["series_words"], c.post(f"{API}/check", json=ask()).json()["series_words"], start(c)["series_words"]}
    assert len(said) == 1 and ("not the prices of the day" in min(said)) == bool(words) and (words or "") in min(said)


# ------------------------------------------------------------------------------------------------ 6. the draw
def by_hash(dates, seed: str) -> list[str]:
    return sorted(map(str, dates), key=lambda d: hashlib.sha256(f"{seed}|{d}".encode()).hexdigest())


def play(c: TestClient, sid: str, choices) -> list[dict]:
    return [decide(c, sid, n, choice).json() for n, choice in enumerate(choices, 1)]


def test_a_random_draw_can_be_repeated_by_anyone_once_it_is_over(use, tmp_path):
    c, days = use(world(tmp_path)), weekdays()
    sid = start(c, count=5, seed="abc")["id"]
    assert private(tmp_path, sid)["dates"] == by_hash(days, "abc")[:5]
    play(c, sid, ["skip"] * 5)
    drawn = c.get(f"{API}/sets/{sid}").json()["drawn"]
    assert drawn["seed"] == "abc" and drawn["chosen_from"] == [str(d) for d in days] and [x["date"] for x in drawn["dates"]] == by_hash(drawn["chosen_from"], drawn["seed"])[:5]
    second = start(c, count=5, seed="abc")["id"]  # the same seed again: what was seen is not drawn twice
    left = [d for d in days if str(d) not in private(tmp_path, sid)["dates"]]
    assert private(tmp_path, second)["dates"] == by_hash(left, "abc")[:5]
    third = private(tmp_path, start(c, count=5, repeats=True, seed="abc")["id"])  # seen days are allowed, those that wait in the open set are not
    assert third["dates"] == by_hash([d for d in days if str(d) not in private(tmp_path, second)["dates"]], "abc")[:5] == private(tmp_path, sid)["dates"]
    free = [private(tmp_path, start(c, count=2, seed=None)["id"]) for _ in range(2)]
    assert free[0]["seed"] != free[1]["seed"] and len({m["coin_seed"] for m in free}) == 2 and not set(free[0]["dates"]) & set(free[1]["dates"])


def test_days_in_a_row_really_follow_each_other(use, tmp_path):
    days = [d for d in weekdays(date(2025, 11, 10), date(2025, 12, 5)) if d != date(2025, 11, 27)]  # Thanksgiving: nothing is stored and nothing is missing
    half, hole = date(2025, 11, 28), date(2025, 11, 18)
    write(tmp_path, [without(day_bars(d), d, "13:15", "17:00") if d == half else day_bars(d) for d in days if d != hole])
    c, usable = use(tmp_path), [d for d in days if d not in (half, hole)]
    first, second = [d for d in usable if d < hole], [d for d in usable if d > hole]  # a weekday that is simply not there breaks the row; the half day does not
    starts = [d for part in (first, second) for d in part[:len(part) - 4]]
    assert c.post(f"{API}/check", json=ask(count=5, order="in_a_row")).json()["dates"]["runs"] == len(starts) == 9
    for seed in ("s1", "s2", "s3"):
        meta = private(tmp_path, start(use(tmp_path), count=5, order="in_a_row", seed=seed)["id"])
        k = usable.index(date.fromisoformat(by_hash(starts, seed)[0]))
        assert meta["dates"] == [str(d) for d in usable[k:k + 5]] and meta["pool"] == [str(d) for d in starts]
        shutil.rmtree(tmp_path / "practice")
    sid = start(c, count=8, order="in_a_row")["id"]
    play(c, sid, ["long"] * 8)
    drawn = c.get(f"{API}/sets/{sid}").json()["drawn"]
    assert drawn["inside"] == [str(half)] and [x for x in drawn["left_out"] if x["date"] == str(half)][0]["reason"] == "half_day_or_early_end"
    assert [x["date"] for x in drawn["dates"]] == sorted(x["date"] for x in drawn["dates"])


def test_seen_and_partly_seen_days(use, tmp_path):
    c = use(world(tmp_path))
    write(tmp_path, [day_bars(d) for d in weekdays()], "ESZ2025")

    def counts(session="new_york", **k) -> tuple:
        d = c.post(f"{API}/check", json=ask(session, **k)).json()["dates"]
        return d["unseen"], d["partly_seen"], d["seen"], d["waiting"]
    sid = start(c, count=5)["id"]
    play(c, sid, ["long", "skip"]), c.get(f"{API}/sets/{sid}/rounds/3")
    assert counts() == counts(symbol="MNQ") == (23, 0, 2, 3)  # NQ and MNQ are one price; what waits is only counted, and the round being looked at not even as seen
    assert counts("london") == (23, 2, 0, 3) and counts(symbol="ES") == (25, 0, 0, 3)
    c.post(f"{API}/sets/{sid}/stop")
    assert counts() == (22, 1, 2, 0) and counts("asia") == (22, 3, 0, 0)  # the third was looked at and never decided; the last two are as new as before
    other = start(c, "london", 20, seed="s7")["id"]
    assert not set(private(tmp_path, sid)["dates"][:3]) & set(private(tmp_path, other)["dates"])


def test_too_few_days_are_refused_with_what_can_be_done(use, tmp_path):
    c = use(world(tmp_path, days=weekdays()[:7]))
    r = c.post(f"{API}/sets", json=ask(count=8))
    d = r.json()["detail"]
    assert r.status_code == 409 and (d["kind"], d["unseen"], d["eligible"]) == ("not_enough", 7, 7) and "8 days" in d["message"] and "choose fewer days" in d["message"]
    checked = c.post(f"{API}/check", json=ask(count=8)).json()
    assert checked["ok"] is False and checked["problems"] == [{"field": "count", "message": d["message"]}]
    play(c, start(c, count=5)["id"], ["skip"] * 5)
    d = c.post(f"{API}/sets", json=ask(count=5)).json()["detail"]
    assert (d["unseen"], d["eligible"]) == (2, 7) and "allow days you have already seen" in d["message"]
    assert start(c, count=5, repeats=True)["count"] == 5
    d = c.post(f"{API}/sets", json=ask(count=3, repeats=True)).json()["detail"]
    assert d["waiting"] == 5 and "finish or stop an open set" in d["message"]


# ------------------------------------------------------------------------------------------------ the settings
@pytest.mark.parametrize("more, field, words", [
    ({"stop_points": 0}, "stop_points", "above zero"), ({"target_points": -5}, "target_points", "above zero"), ({"stop_points": 20.1}, "stop_points", "Write 20 or 20.25"),
    ({"target_points": 0.1}, "target_points", "Write 0.25"), ({"stop_points": "20"}, "stop_points", "in points"), ({"target_points": 1e400}, "settings", "could not be read"),
    ({"contracts": 1.5}, "contracts", "whole number"), ({"contracts": 10 ** 400}, "contracts", "whole number"), ({"stop_points": 10 ** 400}, "stop_points", "in points"),
    ({"contracts": 101}, "contracts", "1 to 100"), ({"contracts": True}, "contracts", "whole number"),
    ({"at": "17:30"}, "at", "rests from 17:00 to 18:00"), ({"at": "18:05"}, "at", "only begun"), ({"at": "9"}, "at", "Write a time"), ({"at": "24:00"}, "at", "Write a time"),
    ({"flat_at": "09:35"}, "flat_at", "after the decision"), ({"flat_at": "17:30"}, "flat_at", "Write 17:00"), ({"flat_at": "19:00"}, "flat_at", "after the decision"),
    ({"warmup_minutes": 9}, "warmup_minutes", "from 10 to 600"), ({"warmup_minutes": 601}, "warmup_minutes", "from 10 to 600"),
    ({"at": "19:00", "flat_at": "20:00", "warmup_minutes": 61}, "warmup_minutes", "longest warm-up before 19:00 in New York is 60 minutes"),
    ({"commission_per_side": -1}, "commission_per_side", "below zero"), ({"slippage_ticks": -1}, "slippage_ticks", "below zero"), ({"slippage_ticks": 0.5}, "slippage_ticks", "whole number"),
    ({"bar_minutes": 3}, "bar_minutes", "1 or 5"), ({"bar_minutes": 5, "at": "09:33"}, "at", "full 5 minutes"), ({"session": "paris"}, "session", "New York, London or Asia"),
    ({"symbol": "ZZ"}, "symbol", "not a futures contract"), ({"symbol": "RTY"}, "symbol", "No one-minute or five-minute prices"), ({"stop": 20}, "stop", "not a setting")])
def test_a_setting_that_cannot_be_used_says_why_beside_its_field(more, field, words, use, tmp_path):
    c = use(world(tmp_path, days=weekdays()[:5]))
    if more.get("target_points") == 1e400:
        sent = json.dumps(ask(**more)).replace("Infinity", "1e400")
        r = c.post(f"{API}/check", content=sent).json()
        assert [p["field"] for p in r["problems"]] == ["target_points"]
        return
    r = c.post(f"{API}/check", json=ask(count=1, **more)).json()
    assert r["ok"] is False and [p["field"] for p in r["problems"]] == [field] and words in r["problems"][0]["message"], r["problems"]
    refused = c.post(f"{API}/sets", json=ask(count=1, **more))
    assert refused.status_code == 422 and refused.json()["detail"]["problems"] == r["problems"] and not (tmp_path / "practice").exists()
    assert not re.search(r"[\u2014`_{}]|/api|null", r["problems"][0]["message"])


def test_settings_the_engine_does_not_take_are_refused_before_a_day_is_drawn(use, tmp_path, monkeypatch):
    """A round that could never be calculated must not be drawn. The engine's own words can name the contract, so they are not passed on."""
    from strata.futures import plan as FP
    c = use(world(tmp_path, days=weekdays()[:5]))

    def refuses(plan, store):
        assert plan["entry"] == {"type": "at_time", "at": {"clock": "09:35", "zone": "America/New_York"}} and plan["exits"]["stop"] == 20
        raise FP.PlanError([FP.Problem("exits.stop", f"{CONTRACT} never moved this far on 2025-10-13"), FP.Problem("somewhere.else", CONTRACT)])
    monkeypatch.setattr(FP, "parse", refuses)
    r = c.post(f"{API}/sets", json=ask())
    assert r.status_code == 422 and [p["field"] for p in r.json()["detail"]["problems"]] == ["stop_points", "settings"] and not (tmp_path / "practice").exists()
    assert CONTRACT not in r.text and "2025" not in r.text


def test_a_time_that_fails_on_most_days_is_practised_on_the_others(use, tmp_path):
    """07:30 in Tokyo is 18:30 in New York the evening before in summer, and 17:30, when the market rests, in winter. What the count promises, the draw keeps."""
    days = [d for d in weekdays(date(2025, 10, 6), date(2025, 12, 19)) if d not in (date(2025, 11, 27), date(2025, 11, 28))]
    c = use(world(tmp_path, "asia", days=days))
    body = ask("asia", 5, at="07:30", warmup_minutes=30, flat_at="12:00")
    told = c.post(f"{API}/check", json=body).json()
    summer = [str(d) for d in days if d < date(2025, 11, 3)]
    assert told["ok"] and told["dates"]["eligible"] == len(summer) == 20 and 2 * len(summer) < len(days)
    sid = c.post(f"{API}/sets", json=body).json()["id"]
    dates = [decide(c, sid, n).json() for n in range(1, 6)]
    assert all(r["date"] in summer and r["trade"] for r in dates) and c.get(f"{API}/sets/{sid}").json()["state"] == "finished"


def test_settings_are_completed_and_said_in_money(use, tmp_path):
    c = use(world(tmp_path, days=weekdays()[:5]))
    r = c.post(f"{API}/check", json={"settings": {"symbol": "nq", "contracts": 2}, "count": 5}).json()
    assert r["ok"] and r["settings"] == {"symbol": "NQ", "bar_minutes": 1, "session": "new_york", "at": "09:35", "warmup_minutes": 90, "contracts": 2, "stop_points": 20, "target_points": 40,
                                         "flat_at": "16:00", "commission_per_side": 2.25, "slippage_ticks": 1}
    m = r["money"]  # by hand: 20 points x $20 x 2 = $800, 40 points = $1,600; 2 x 2 x $2.25 = $9 commission, one tick of $5 on 2 contracts = $10 at the stop
    assert (m["risk"], m["target"], m["costs"], m["risk_with_costs"], m["target_after_costs"]) == (800, 1600, 19, 819, 1591)
    assert m["words"] == "If the stop is hit you lose $819: $800 to the stop and $19 in costs. If the target is hit you make $1,591 after $9 in commission. You are filled at the next open, 1 tick worse."
    assert [(s["id"], s["at"], s["warmup_minutes"], s["flat_at"], s["from"], s["until"]) for s in c.get(f"{API}/options").json()["sessions"]] == [
        ("new_york", "09:35", 90, "16:00", "09:30", "16:00"), ("london", "08:15", 60, "13:00", "08:00", "13:00"), ("asia", "09:15", 60, "15:00", "09:00", "15:00")]
    assert [c.post(f"{API}/check", json=ask(s)).json()["longest_warmup"] for s in ("new_york", "london", "asia")] == [600, 555, 75]
    for bad in (b"", b"[1]", b"{", b'{"settings": {"stop_points": NaN}}', b"[" * 100_000, b"x" * 70_000):
        r = c.post(f"{API}/sets", content=bad)
        assert (r.status_code, r.json()["detail"]["kind"]) == (422, "bad_request")
