"""V14: an ordinary question and its follow-up work every time.

First part: a typed question is read as one of the ready questions only when it says exactly what that question asks."""
from __future__ import annotations

import importlib.util
import json
import random
import sqlite3
import sys
from pathlib import Path

import pytest

from strata.ai import claude_code as CC
from strata.plan import starters as ST
from tests.test_v12_claude_code import wait, wait_for
from tests.test_v2_research import tmp_settings  # noqa: F401  (fixture)

# ------------------------------------------------------------------------------------------------ typed ready questions (A10)
_ROW = {"daily": ["2020-01-02", "2026-12-04", 1740], "minutes": ["2023-01-03", "2026-12-04", 980], "options": ["2025-01-02", "2026-12-04", 480]}
HAVE = {"symbols": {"SPY": _ROW, "QQQ": _ROW}, "futures": False}


def read(question: str) -> dict | None:
    return ST.read(question, HAVE)


def fields(question: str) -> dict | None:
    """The ready question's id and only the fields the text sets otherwise than the question's own defaults."""
    r = read(question)
    if r is None:
        return None
    item = next(i for g in ST.listing(HAVE) for i in g["items"] if i["id"] == r["id"])
    usual = {f["key"]: f["default"] for f in item["fields"]}
    return {"id": r["id"], **{k: v for k, v in r["values"].items() if v != usual[k]}}


# each asks for something no ready question has a field for; taken without it, the answer would be to another question
MORE = [
    ("How often does SPY's opening five-minute candle predict the rest of the day on Fridays?", "Fridays"),
    ("How often does SPY's opening five-minute candle predict the rest of the day in August?", "August"),
    ("How often does SPY's opening five-minute candle predict the rest of the day when the market is volatile?", "volatile days"),
    ("How often does SPY's opening five-minute candle predict the rest of the day after a gap up?", "after a gap up"),
    ("How often does SPY's opening five-minute candle predict the rest of the day after a red day?", "after a red day"),
    ("How often does SPY's opening five-minute candle predict the rest of the day until noon?", "until noon"),
    ("How often does SPY's opening five-minute candle predict the rest of the day since last year?", "since last year"),
    ("How often does SPY's opening five-minute candle fail to predict the rest of the day?", "the opposite"),
    ("How often does SPY's opening five-minute candle not predict the rest of the day?", "the opposite"),
    ("Does SPY's first five-minute candle predict the direction of the next five minutes?", "the next five minutes"),
    ("Does SPY's first five-minute candle predict the next day's direction?", "the next day"),
    ("Does SPY's last five-minute candle predict the next day's direction?", "the last candle"),
    ("How often does SPY's opening five-minute candle predict QQQ's direction?", "another instrument"),
    ("How far does SPY go when its opening five-minute candle predicts the rest of the day?", "how far"),
    ("When SPY falls 1% in a day, how often does it close higher the next day on high volume?", "high volume"),
    ("When SPY falls 1% in a day, how often does it open higher the next day?", "the open, not the close"),
    ("When SPY falls 1% in a day, how much does it rise the next day?", "how much"),
    ("When SPY falls 1% in a day, how often does it rise all morning the next day?", "all morning"),
    ("When SPY falls exactly 1% in a day, is it up the next day at noon?", "at noon"),
    ("When SPY falls less than 1% in a day, how often is it higher the next day?", "less than"),
    ("When SPY gaps up 0.5% and fills the gap, how often does it close above its open?", "fills the gap"),
    ("When SPY gaps up less than 0.5%, how often does it close above its open?", "less than"),
    ("When SPY gaps up 0.5%, how often does it trade above its open at lunch?", "at lunch"),
    ("When SPY gaps up 0.5%, how often does it not close above its open?", "the opposite"),
    ("Backtest buying a 0DTE SPY call at 9:35 and selling at 15:30 on Mondays", "Mondays"),
    ("Backtest buying a 0DTE SPY call at 9:35 and selling at 15:30 with a stop", "a stop"),
    ("Backtest selling a 0DTE SPY call at 9:35 and buying it back at 15:30", "sold first"),
    ("Backtest shorting a 0DTE SPY put at 9:35, out at 15:30", "sold short"),
    ("Backtest an out-of-the-money 0DTE SPY call from 9:35 to 15:30", "out of the money"),
    ("Backtest a 0DTE SPY call spread from 9:35 to 15:30", "a spread"),
    ("Backtest two 0DTE SPY calls from 9:35 to 15:30", "two contracts"),
    ("Backtest a 0DTE SPY call from 9:35 to 15:30 every other day", "every other day"),
    ("Backtest a 0DTE SPY call from 9:35 to 15:30, commission free", "no commission"),
    ("Would a 0DTE SPY call from 9:35 to 15:30 have beaten buying the shares?", "against the shares"),
]
# the same harmless words put together so that they ask something else: a list of allowed words alone would take all of these
OTHER_ORDER = [
    ("How often does SPY fall 1% the day after an up day?", "the fall is what is asked, not the condition"),
    ("When SPY closes above its open, how often does it gap down 0.5% or more?", "the gap is what is asked"),
    ("Does the rest of the day predict SPY's opening five-minute candle?", "the other way round"),
    ("How often does SPY's opening five-minute candle predict the first hour?", "the first hour"),
    ("How often does SPY's opening five-minute candle predict the first fifteen minutes?", "the first fifteen minutes"),
    ("How often does SPY's opening five-minute candle predict the whole day?", "the whole day holds the candle itself"),
    ("Buy a same-day SPY put after a green opening candle and a call after a red one, in at 09:35 and out at 15:30", "the opposite trade"),
    ("Buy a same-day SPY call after a green opening candle and a put after a green one, in at 09:35 and out at 15:30", "both after green"),
    ("Buy a same-day SPY call after a red opening candle, in at 09:35 and out at 15:30", "only after a red candle"),
    ("Buy a same-day SPY call at 10:00 and buy it again at 15:30", "two purchases"),
    ("Sell a same-day SPY call at 10:00 and buy it back at 15:30", "sold first"),
    ("Sell at 10:00 and buy at 15:30 a same-day SPY call", "sold first"),
    ("Buy a same-day SPY call, out at 10:00 and in at 15:30", "out before in"),
    ("Buy a same-day SPY call at 10:00, 11:00 and 12:00 and sell it at 15:30", "three entries"),
    ("Buy a same-day SPY call at 12:30 am and sell it at 15:30", "half past midnight"),
    ("Buy a next-day SPY call at the money at 10:00 and sell it at 15:30", "another expiration"),
    ("Buy a same-day SPY call in the money at 10:00 and sell it at 15:30", "in the money"),
    ("Buy a same-day SPY call at the money at 10:00 and sell it at 15:30. What was left after $0.70 a contract round trip and 3% slippage?", "the commission is for both ways"),
    ("Buy a same-day SPY call at the money at 10:00 and sell it at 15:30. What was the worst trade?", "the worst trade"),
    ("After SPY falls 1% or more in a day, how often is the next day down?", "down"),
    ("After SPY falls 1% or more in a day, how often is the next day up 1%?", "up by a size"),
    ("After SPY falls 1% or more in a week, how often is the next day up?", "a week"),
    ("After SPY falls 1% or more in a day, how often is the next week up?", "the next week"),
    ("After SPY falls 1% or more two days in a row, how often is the next day up?", "two days"),
    ("After SPY falls 1% to 2% in a day, how often is the next day up?", "between two sizes"),
    ("After SPY falls 1% or more in a day, how often is QQQ up the next day?", "two instruments"),
    ("How often does SPY close below its open after a gap down of 0.5% or more?", "below"),
    ("How often does SPY close up after a gap down of 0.5% or more?", "up from yesterday's close is another question than above its open"),
    ("How often does SPY close above yesterday's close after a gap down of 0.5% or more?", "yesterday's close"),
    ("How often does TSLA close above its open after a gap down of 0.5% or more?", "nothing stored for TSLA"),
    ("How often did SPY's opening five-minute candle predict the rest of the day? Why?", "why"),
    ("How often did SPY's opening five-minute candle predict the rest of the day, and QQQ's?", "two instruments"),
    ("How often did SPY's opening five-minute candle predict the rest of the day, when it moved less than 0.25%?", "small candles"),
    ("What happens if the first candle has to be at least 0.25% either way?", "a follow-up, not a question of its own"),
    ("How often did SPY finish a calendar year higher than it began?", "another question"),
    ("After SPY falls 1% or more in a day, how often is the next day up until 2024?", "with 2024 or without it"),
    ("After SPY falls 1% or more in a day, how often is the next day up in 2019 and 2022?", "two years with others between them"),
    ("After SPY falls 1% or more in a day, how often is the next day up outside 2020?", "all but a year"),
    ("After SPY falls 1% or more in a day, how often is the next day up in every May?", "one month of every year"),
    ("After SPY falls 1% or more in a day in 2020, how often is the next day up in 2021?", "two periods"),
    ("", "nothing"),
]


@pytest.mark.parametrize("question,lost", MORE + OTHER_ORDER)
def test_a_question_that_asks_for_something_more_is_not_taken_as_a_ready_question(question, lost):
    r = read(question)
    assert r is None, f"read as: {r and r['question']} (lost: {lost})"


# a plain sentence, and the fields it sets, written by hand
SAME = [
    ("How often did SPY's opening five-minute candle predict the rest of the day?", {"id": "opening-candle"}),
    ("How often did SPY’s opening five-minute candle predict the rest of the day? Compare with always guessing up.", {"id": "opening-candle"}),
    ("How often did QQQ's first 5 minute candle predict the rest of the day?", {"id": "opening-candle", "symbol": "QQQ"}),
    ("Does the first 15 minute candle of SPY tell the direction of the rest of the day?", {"id": "opening-candle", "minutes": 15}),
    ("how often does spy's opening 15-minute candle point the same way as the rest of the day when it moves at least 0.25%", {"id": "opening-candle", "minutes": 15, "min_move": 0.25}),
    ("How often does SPY close above its open after a gap down of 1% or more?", {"id": "gap", "percent": 1.0}),
    ("When SPY gaps down 0.5% or more, how often does it close above its open?", {"id": "gap"}),
    ("When QQQ gaps up 0.75%, how often does it close above its open?", {"id": "gap", "symbol": "QQQ", "side": "up", "percent": 0.75}),
    ("What percent of the time does SPY close higher the next day after it falls 1%?", {"id": "day-after"}),
    ("When SPY falls 1% in a day, how often does it close higher the next day?", {"id": "day-after"}),
    ("After SPY drops 2% in a day, how often is the next day up?", {"id": "day-after", "percent": 2.0}),
    ("How often is QQQ up the day after it rises 1.5% or more?", {"id": "day-after", "symbol": "QQQ", "side": "up", "percent": 1.5}),
    ("After a 1% down day in SPY, how often is the next day up?", {"id": "day-after"}),
    ("After SPY falls 1% or more in a day, how often is the next day up since 2020?", {"id": "day-after", "start": "2020-01-01"}),
    ("In 2024, how often does SPY close above its open after a gap down of 0.5% or more?", {"id": "gap", "start": "2024-01-01", "end": "2024-12-31"}),
    ("How often does SPY close above its open after a gap down of 0.5% or more since March 2020?", {"id": "gap", "start": "2020-03-01"}),
    ("How often did SPY's opening five-minute candle predict the rest of the day during February 2024?", {"id": "opening-candle", "start": "2024-02-01", "end": "2024-02-29"}),
    ("How often did SPY's opening five-minute candle predict the rest of the day from 2018 to 2021?", {"id": "opening-candle", "start": "2018-01-01", "end": "2021-12-31"}),
    ("Buy a 0DTE SPY call at 10:00 and sell it at 15:30 between Dec 2024 and 2025", {"id": "timed-option", "start": "2024-12-01", "end": "2025-12-31"}),
    ("0dte SPY put from 9:35 am to 3:30 pm", {"id": "timed-option", "right": "put", "enter": "09:35"}),
    ("Backtest buying a 0DTE SPY call at 9:35 and selling at 15:30", {"id": "timed-option", "enter": "09:35"}),
    ("Backtest buying a 0DTE SPY call at the money at 10:00 and selling it at 15:30.", {"id": "timed-option"}),
    ("Buy a 0DTE SPY call at 10:00 and sell it at 15:30, $0.70 a contract each way and 3% slippage", {"id": "timed-option"}),
    ("Buy a same-day SPY call at 10 am and sell it at 3:30 pm. What was left after $1 a contract each way and 5% slippage?", {"id": "timed-option", "commission": 1.0, "slippage": 5.0}),
    # half past nine to half past twelve in Los Angeles is 12:30 to 15:30 in New York: a zone said once is meant for both times
    ("Buy a same-day SPY call at 9:30 and sell it at 12:30 Pacific", {"id": "timed-option", "enter": "12:30"}),
    ("Buy one SPY ATM same-day call on a green opening candle and a put on red, skip flat. Enter at 06:35 Pacific and exit at 12:30 Pacific. Use recorded option trades only, "
     "$0.70 per contract per side and 3% adverse slippage. How much did I actually keep?", {"id": "candle-options"}),
]


@pytest.mark.parametrize("question,want", SAME)
def test_a_ready_question_in_other_plain_words_is_understood(question, want):
    assert fields(question) == want


def test_every_ready_question_typed_as_the_page_shows_it_is_that_question():
    shown = [(i["id"], i["question"]) for g in ST.listing(HAVE) for i in g["items"]]
    assert len(shown) == 6
    assert [(i, fields(q)) for i, q in shown] == [(i, {"id": i}) for i, _ in shown]


def test_a_ready_question_with_changed_fields_says_all_of_them_and_is_read_back_as_the_same_plans():
    """What the page shows after "Change it first" is typed again word for word: nothing that was changed may be missing from it."""
    rng = random.Random(14)
    sizes, prices, spans = [0.05, 0.25, 0.75, 1, 1.5, 2.25, 9], [0, 0.35, 0.655, 0.7, 1, 1.25], [(None, None), ("2025-01-02", None), (None, "2026-03-31"), ("2025-01-02", "2026-03-31")]
    shown: dict[str, list] = {}
    for item in [i for g in ST.listing(HAVE) for i in g["items"]]:
        keys = {f["key"]: f for f in item["fields"]}
        for _ in range(80):
            v = {k: rng.choice([c for c, _ in f["choices"]] if f["type"] == "choice" else prices if f["type"] == "dollars" else [1, 2, 10, 250] if f["type"] == "int" else sizes)
                 for k, f in keys.items() if f["type"] not in ("time", "date") and rng.random() < 0.6}
            v["start"], v["end"] = rng.choice(spans)
            if "enter" in keys and (v.get("minutes", 5) > 5 or rng.random() < 0.6):  # not before a longer candle has closed
                v["enter"], v["leave"] = rng.choice([("10:30", "11:00"), ("10:31", "15:59"), ("12:00", "13:05")])
            made = ST.build(item["id"], v, HAVE)
            back = read(made["question"])
            assert back and (back["id"], back["values"], back["plans"]) == (made["id"], made["values"], made["plans"]), made["question"]
            assert shown.setdefault(made["question"], made["plans"]) == made["plans"], f"two different plans are shown as the same question: {made['question']}"
    assert len(shown) > 200


def test_a_small_word_that_is_also_an_instrument_does_not_hide_the_one_that_was_named():
    have = {"symbols": {"SPY": _ROW, "ON": _ROW, "IT": _ROW}, "futures": False}
    assert ST.read("how often does spy close above its open on a gap up of .3 percent", have)["values"]["percent"] == 0.3
    assert ST.read("How often does ON close above its open after a gap down of 0.5% or more?", have)["values"]["symbol"] == "ON"


# ------------------------------------------------------------------------------------------------ who answers (A4, A5, A6)
WORDS = "Would SPY have been a good hold for someone who hates losses, all in all?"  # nothing the built-in readers can place: a model is asked if one may be


@pytest.fixture
def asked(monkeypatch):
    """The other computers a request would have gone to, by name. Nothing is sent: this is under the HTTP libraries' own senders."""
    hosts: list[str] = []

    def recorder(real, wrong):
        def send(self, request, **k):
            if request.url.host in ("127.0.0.1", "localhost", "testserver"):
                return real(self, request, **k)
            hosts.append(request.url.host)
            raise wrong("recorded, not sent", request=request)
        return send
    for name in ("httpx", "httpx2"):
        if importlib.util.find_spec(name):
            m = importlib.import_module(name)
            monkeypatch.setattr(m.Client, "send", recorder(m.Client.send, m.ConnectError))
    return hosts


@pytest.fixture
def older(tmp_settings, monkeypatch, asked):  # noqa: F811
    """The older notebook's own routes, with a key and a spending limit from before Claude Code was chosen, and no market data.
    It is online, so the owner's own Claude Code program is put out of reach: the settings name one that is not there."""
    from fastapi.testclient import TestClient

    from strata.api import settings as S
    from strata.api.app import app
    from strata.core import offline
    for k in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    S.set_setting("claude_code.path", str(tmp_settings / "no-such-program"))
    CC.forget_status()
    assert CC.find_program() is None, "the status asks a program that is found for its version and its sign-in"
    monkeypatch.setattr(offline, "stand_ins", False)  # the real rule: offline is offline, also in a test
    monkeypatch.delenv("STRATA_OFFLINE")
    S.set_secret("ANTHROPIC_API_KEY", "not-a-real-key-0000")
    S.set_setting("llm.spend_limit_usd", 5)
    S.set_setting("llm.max_retries", 0)
    c = TestClient(app)

    def ask(text: str = WORDS, **body) -> dict:
        asked.clear()
        sid = c.post("/api/ai/sessions", json={"title": "t"}).json()["id"]
        r = c.post(f"/api/ai/sessions/{sid}/messages", json={"text": text, **body})
        assert r.status_code == 200, r.text
        return next(m["content"] for m in r.json()["messages"] if m["role"] == "assistant")
    ask.client = c
    return ask


def test_with_claude_code_chosen_no_other_provider_is_asked_from_an_older_notebook(older, asked):
    from strata.api.settings import set_setting
    set_setting("ai.engine", "auto")
    older()
    assert asked, "the key and the limit do lead to the provider when the owner lets Strata choose: the recorder works"
    set_setting("ai.engine", "claude_code")
    said = older()
    assert asked == [] and "unavailable" not in str(said), "nobody else is asked, and that is not told as a fault"
    for more in ({"llm.mode": "model_first"}, {"llm.proposer": "focused"}, {"llm.provider": "anthropic"}):  # settings of the older reader do not bring it back
        for k, v in more.items():
            set_setting(k, v)
        older()
        assert asked == [], more


def test_measuring_with_a_model_that_may_not_be_asked_says_why_and_not_that_there_is_none(older):
    from strata.ai import eval_v7, evalset, intent
    from strata.api.settings import set_setting

    class Nobody:
        store = type("Store", (), {"stored_symbols": staticmethod(lambda: ["SPY"])})

        def __init__(self, why=None):
            self.why = why

        def llm(self):
            return None, self.why
    for measure in (evalset.evaluate, eval_v7.evaluate):
        set_setting("ai.engine", "claude_code")
        with pytest.raises(RuntimeError, match="^Nothing was measured: Claude Code is chosen to answer, and with it no other language model is asked"):
            measure(Nobody(), llm=True)
        set_setting("ai.engine", "auto")
        with pytest.raises(RuntimeError, match="^Nothing was measured: no language model is configured: add a provider key in Settings"):
            measure(Nobody(), llm=True)
        with pytest.raises(RuntimeError, match="^Nothing was measured: the monthly limit is reached"):
            measure(Nobody("the monthly limit is reached"), llm=True)
    assert intent.no_model("x") == "x"


def test_with_claude_code_chosen_a_rewritten_part_of_an_older_plan_goes_to_nobody_and_the_page_says_so(older, asked):
    from strata.ai import toolagent as TA
    from strata.api import db
    from strata.api.settings import set_setting
    set_setting("ai.engine", "claude_code")
    sid = db.create_session("t")["id"]
    plan = {"kind": "study", "symbol": "SPY", "measure": {"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">", "right": "open"}}}
    card = db.add_message(sid, "assistant", "result", {"engine": "tools", "text": "", "plan": {"json": plan, "parts": [{"path": "symbol", "text": "SPY"}]}})
    out = TA.ToolAgent(None, kit=object()).post(sid, "QQQ", plan_edit={"path": "symbol", "old_text": "SPY", "message_id": card["id"]})
    assert asked == [] and out[-1]["kind"] == "error"
    assert "Claude Code is chosen" in out[-1]["content"]["text"] and "Nothing was sent" in out[-1]["content"]["text"]


@pytest.mark.parametrize("offline", [False, True])
@pytest.mark.parametrize("settings", [{"ai.engine": "auto"}, {"ai.engine": "tools"}, {"ai.engine": "rules"}, {"ai.engine": "rules", "llm.mode": "model_first"},
                                      {"ai.engine": "rules", "llm.mode": "rules"}, {"ai.engine": "auto", "llm.provider": "offline"}])
def test_the_answerer_the_page_names_is_the_one_that_is_asked(older, asked, monkeypatch, settings, offline):
    from strata.api.settings import set_setting
    for k, v in settings.items():
        set_setting(k, v)
    if offline:
        monkeypatch.setenv("STRATA_OFFLINE", "1")
    named = CC.status()["otherwise"]
    older()
    assert set(asked) == ({"api.anthropic.com"} if named["paid"] else set()), named
    assert named["kind"] == ("provider" if named["paid"] else "built_in")
    if offline:
        assert not named["paid"], "offline, nobody outside is asked"
    elif settings in ({"ai.engine": "auto"}, {"ai.engine": "tools"}, {"ai.engine": "rules", "llm.mode": "model_first"}):
        assert named["paid"] and "claude" in named["name"], "the owner's own key and settings name this provider"


def test_a_model_on_this_computer_may_be_asked_offline_and_is_named(tmp_settings, monkeypatch):  # noqa: F811
    from strata.ai import toolchat as TC
    from strata.api.settings import set_setting
    from strata.core import offline
    monkeypatch.setattr(offline, "stand_ins", False)
    monkeypatch.setitem(TC._TOOL_CAPABLE, ("http://127.0.0.1:11434", "qwen3:8b"), True)
    set_setting("llm.provider", "ollama")
    set_setting("llm.model.ollama", "qwen3:8b")
    assert CC.otherwise() == {"kind": "local", "name": "ollama:qwen3:8b", "paid": False}


def test_a_time_without_a_city_and_a_question_without_a_symbol_follow_the_settings():
    """Settings said that a clock time is Pacific and that QQQ is meant when none is named; Strata's own reader asked at New York's time, and of SPY (V14)."""
    ask = "Buy one ATM same-day call on a green opening candle and a put on red, skip flat. Enter at 6:35 and exit at 12:30."
    got = lambda **k: ST.read(ask, HAVE, **k)  # noqa: E731
    assert got() is None                                                         # 6:35 in New York is before the open: not guessed
    v = got(clock="America/Los_Angeles")["values"]
    assert (v["enter"], v["leave"], v["symbol"]) == ("09:35", "15:30", "SPY")
    v = ST.read(ask.replace("6:35", "8:35").replace("12:30", "14:30"), HAVE, clock="America/Chicago")["values"]
    assert (v["enter"], v["leave"]) == ("09:35", "15:30")
    assert ST.read(ask.replace("6:35", "9:35 New York").replace("12:30", "15:30"), HAVE, clock="America/Los_Angeles")["values"]["enter"] == "09:35"
    fall = "After a fall of 1% or more in a day, how often is the next day up?"
    assert [ST.read(fall, HAVE, symbol=s)["values"]["symbol"] for s in ("SPY", "QQQ", "NVDA")] == ["SPY", "QQQ", "SPY"]      # one that is not stored is not meant
    named = "After {} falls 1% or more in a day, how often is the next day up?"
    assert ST.read(named.format("SPY"), HAVE, symbol="QQQ")["values"]["symbol"] == "SPY"
    assert ST.read(named.format("IWM"), HAVE, symbol="QQQ") is None                # named and not stored: never another one in its place


def test_a_setting_that_cannot_be_read_is_not_taken_for_not_chosen(tmp_settings, monkeypatch):  # noqa: F811
    from fastapi.testclient import TestClient

    from strata.api import settings as S
    from strata.api.app import app
    S.set_setting("ai.engine", "claude_code")
    c = TestClient(app)
    assert c.get("/api/ask/status").json()["chosen"] is True
    real = S._row

    def unreadable(key):
        if key == "ai.engine":
            raise sqlite3.OperationalError("disk I/O error")
        return real(key)
    monkeypatch.setattr(S, "_row", unreadable)
    r = c.get("/api/ask/status")
    assert r.status_code == 503, "the page then says that it is not known who answers, and sends nothing"
    assert r.json()["detail"] == "Strata could not read its own settings just now, so it is not known who answers questions."
    sid = c.post("/api/ai/sessions", json={"title": "t"}).json()["id"]
    r = c.post(f"/api/ai/sessions/{sid}/messages", json={"text": "How often does SPY close above its open?"})
    assert r.status_code == 422 and "not known who answers" in r.json()["detail"], "the older notebook does not fall back to a model either"
    monkeypatch.setattr(S, "_row", real)
    assert c.get("/api/ask/status").json()["chosen"] is True


def test_before_there_is_a_database_the_usual_settings_hold(tmp_settings, tmp_path):  # noqa: F811
    from strata.config import override_settings
    override_settings(data_dir=tmp_path / "nothing-here-yet")
    s = CC.status()
    assert s["engine"] == "auto" and s["chosen"] is False


# ------------------------------------------------------------------------------------------------ a conversation goes on (C1, C4, F1)
PROGRAM = r'''#!{python}
"""A stand-in for the claude program that keeps its sessions as the real one is taken to: a new id may not exist yet, and one that is
gone on with must. What it is sent is written down; what it says is the next entry of script.json. Never the real program."""
import json, os, sys, time
here = os.path.dirname(os.path.abspath(__file__))
args = sys.argv[1:]
if args[:1] == ["--version"]:
    print("9.9.9 (Claude Code)"); sys.exit(0)
if args[:2] == ["auth", "status"]:
    print(json.dumps({"loggedIn": True})); sys.exit(0)
said, log = sys.stdin.read(), os.path.join(here, "asked.jsonl")
n = sum(1 for _ in open(log)) if os.path.exists(log) else 0
script = json.load(open(os.path.join(here, "script.json")))
do = script[min(n, len(script) - 1)]
new = "--session-id" in args
sess = args[args.index("--session-id" if new else "--resume") + 1]
with open(log, "a") as f:
    f.write(json.dumps({"said": said, "new": new, "session": sess, "prompt": args[args.index("--append-system-prompt") + 1], "env": sorted(os.environ)}) + "\n")
def out(o):
    print(json.dumps(o), flush=True)
kept = os.path.join(here, "session-" + sess)
if new == os.path.exists(kept) or do.get("dies_first"):
    sys.stderr.write((f"Error: Session ID {sess} is already in use." if new else f"No conversation found with session ID: {sess}") + "\n"); sys.exit(1)
out({"type": "system", "subtype": "init", "session_id": sess, "model": "claude-stand-in", "mcp_servers": [{"name": "strata", "status": do.get("tools", "connected")}]})
open(kept, "w").close()
if do.get("hangs"):
    time.sleep(60)
for i, (tool, given, answer) in enumerate(do.get("calls", [])):
    out({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": f"t{i}", "name": "mcp__strata__" + tool, "input": given}]}})
    time.sleep((do.get("waits") or [0])[min(i, len(do.get("waits") or [0]) - 1)])
    out({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": f"t{i}", "content": answer if isinstance(answer, str) else json.dumps(answer), "is_error": isinstance(answer, str)}]}})
out({"type": "result", "subtype": "success", "is_error": False, "result": do.get("say", "Written words."), "session_id": sess})
'''


@pytest.fixture
def talk(tmp_settings, monkeypatch):  # noqa: F811
    """talk(entry, entry, ...) writes what the stand-in does from now on, one entry per start; talk.asked() is what it was sent."""
    from strata.api.settings import set_setting
    monkeypatch.delenv("STRATA_OFFLINE", raising=False)
    folder = tmp_settings / "program"
    folder.mkdir()
    prog = folder / "claude"
    prog.write_text(PROGRAM.replace("{python}", sys.executable))
    prog.chmod(0o755)
    set_setting("claude_code.path", str(prog))
    set_setting("ai.engine", "claude_code")  # V14: a question reaches Claude Code only while it is the one chosen
    (tmp_settings / "plan_results").mkdir()
    monkeypatch.setattr(CC, "STOP_GRACE_SECONDS", 0.5)
    CC.forget_status()

    def say(*entries):
        (folder / "script.json").write_text(json.dumps([{}] * len(say.asked()) + list(entries)))
    say.asked = lambda: [json.loads(x) for x in (folder / "asked.jsonl").read_text().splitlines()] if (folder / "asked.jsonl").exists() else []
    say.folder = folder
    yield say
    for sid in list(CC._RUNS):
        CC.stop(sid)
        wait(sid)
    CC._RUNS.clear()
    CC.forget_status()


def _stopped_first_turn(talk) -> str:
    talk({"hangs": True})
    sid = CC.start("How often does SPY close above its open?")["conversation"]
    wait_for(lambda: talk.asked() and CC._RUNS[sid].get("st", {}).get("started_session"))
    CC.stop(sid)
    assert wait(sid)["turns"][0]["status"] == "stopped"
    return sid


def test_after_a_stopped_first_question_the_next_one_is_answered(talk):
    sid = _stopped_first_turn(talk)
    talk({"say": "It closed higher about half the time."}, {"say": "Because it drifts."})
    CC.start("And QQQ?", sid)
    t = wait(sid)["turns"][1]
    assert t["status"] == "done" and t["error"] is None, "before, every later question went to a session that does not exist, for good"
    first, second = talk.asked()
    assert second["new"] and second["session"] != first["session"], "neither gone on with (it never finished) nor begun again under a number in use"
    assert second["said"].endswith("The user now asks:\nAnd QQQ?") and '"How often does SPY close above its open?"' in second["said"] and "stopped before an answer" in second["said"]
    CC.start("Why?", sid)
    wait(sid)
    third = talk.asked()[2]
    assert not third["new"] and third["session"] == second["session"] and third["said"] == "Why?", "the session that did answer is gone on with"


def test_after_a_first_question_whose_tools_did_not_start_the_next_one_is_answered(talk):
    talk({"tools": "failed", "hangs": True}, {"say": "Here it is."})
    sid = CC.start("one")["conversation"]
    assert wait(sid)["turns"][0]["error"]["kind"] == "tools_unavailable"
    CC.start("two", sid)
    assert wait(sid)["turns"][1]["status"] == "done"


def test_a_conversation_whose_session_is_gone_starts_a_new_one_by_itself_and_only_once(talk):
    rid = "48f1880a8146"
    talk({"calls": [["run_study", {}, {"result_id": rid, "status": "confirmed", "figures": {"percent": 50.92}}]], "say": "It closed higher 50.9% of the time."},
         {}, {"say": "The market drifts up."})
    sid = CC.start("How often does SPY close above its open?")["conversation"]
    wait(sid)
    for f in talk.folder.glob("session-*"):
        f.unlink()  # another Mac, or Claude Code cleaned up after itself
    CC.start("Why?", sid)
    t = wait(sid)["turns"][1]
    assert t["status"] == "done" and t["text"] == "The market drifts up." and t["error"] is None
    one, two, three = talk.asked()
    assert not two["new"] and two["session"] == one["session"] and three["new"] and three["session"] != one["session"]
    for told in ('"How often does SPY close above its open?"', "It closed higher 50.9% of the time.", rid, "The user now asks:\nWhy?"):
        assert told in three["said"], told
    assert t["figures_check"]["not_found"] == [] and len(talk.asked()) == 3
    talk({"dies_first": True}, {"dies_first": True}, {"dies_first": True})
    CC.start("And then?", sid)
    t = wait(sid)["turns"][2]
    assert t["status"] == "failed" and len(talk.asked()) == 5, "a program that cannot start at all is not started over and over"


def test_a_turn_that_was_answered_from_an_older_strata_still_goes_on(talk):
    """Before V14 a session counted as started at the program's first line. Such a conversation, interrupted then, is healed too."""
    from strata.api import db
    sid = _stopped_first_turn(talk)
    db.update_session(sid, state={**db.get_session(sid)["state"], "claude_started": True})
    for f in talk.folder.glob("session-*"):
        f.unlink()
    talk({}, {"say": "Half of the time."})
    CC.start("And now?", sid)
    assert wait(sid)["turns"][1]["text"] == "Half of the time."


def test_the_same_request_sent_twice_is_one_question(talk):
    from fastapi.testclient import TestClient

    from strata.api.app import app
    talk({"say": "Once."})
    c = TestClient(app)
    ask = lambda **k: c.post("/api/ask", json={"text": "How often does SPY close above its open?", **k})  # noqa: E731
    first = ask(request="req-0001-abcdef").json()
    assert first == {"conversation": first["conversation"], "turn": 1}
    assert ask(request="req-0001-abcdef").json() == first, "also while the first is being answered, when another question here would be refused"
    wait(first["conversation"])
    CC._RUNS.clear()  # Strata was quit in between
    assert ask(request="req-0001-abcdef").json() == first and len(talk.asked()) == 1
    # another question under the same number is another question, and so is the same words with another number, or with none
    assert c.post("/api/ask", json={"text": "And QQQ?", "request": "req-0001-abcdef"}).json()["conversation"] != first["conversation"]
    assert ask(request="req-0002-abcdef").json()["conversation"] != first["conversation"]
    wait_for(lambda: CC.running_count() == 0)
    assert ask().json()["conversation"] != first["conversation"]
    wait_for(lambda: CC.running_count() == 0)
    follow = {"text": "Why?", "conversation": first["conversation"], "request": "req-0003-abcdef"}
    assert c.post("/api/ask", json=follow).json() == c.post("/api/ask", json=follow).json() == {"conversation": first["conversation"], "turn": 2}
    wait(first["conversation"])
    assert [t["question"] for t in CC.conversation(first["conversation"])["turns"]] == ["How often does SPY close above its open?", "Why?"]


def test_a_follow_up_written_while_the_tools_start_is_kept_with_the_ordinary_notice(talk):
    study = {"result_id": "48f1880a8146", "status": "confirmed", "figures": {"k": 1385, "n": 2720, "percent": 50.919}}
    talk({"calls": [["run_study", {}, study]], "say": "It closed higher on 1,385 of 2,720 sessions."}, {"tools": "pending", "say": "It did not on 1,335 sessions."},
         {"tools": "pending", "say": "Roughly 88.8% would be my guess."})
    sid = CC.start("How often does SPY close above its open?")["conversation"]
    wait(sid)
    CC.start("And how often not?", sid)
    CC._RUNS and wait(sid)
    CC.start("And in the rain?", sid)
    _, right, guess = wait(sid)["turns"]
    assert right["status"] == "done" and right["text"] == "It did not on 1,335 sessions."  # 2,720 - 1,385: right, and refused before
    assert guess["status"] == "done" and guess["figures_check"]["not_found"] == ["88.8%"], "kept, and the page names the figure no calculation holds"


def test_a_first_answer_with_a_figure_and_nothing_calculated_is_refused_also_after_a_question_that_calculated_nothing(talk):
    talk({"tools": "pending", "say": "You can ask about SPY."}, {"tools": "pending", "say": "About 61.3% of the time."})
    sid = CC.start("What can I ask?")["conversation"]
    assert wait(sid)["turns"][0]["status"] == "done"
    CC.start("How often does it close higher?", sid)
    t = wait(sid)["turns"][1]
    assert t["status"] == "failed" and t["error"]["kind"] == "tools_unavailable" and t["figures_check"] is None


# ------------------------------------------------------------------------------------------------ follow-ups about the conversation's results
PLANS = json.loads((Path(__file__).parent / "plan_changes.json").read_text())["plans"]
FIRST, AT_ELEVEN, QQQ, CLOSES = "1a" * 6, "2b" * 6, "3c" * 6, "4d" * 6


def _keep(folder, rid: str, plan: dict, headline: str, **figures) -> dict:
    """A stored result as the tools leave it, and what the run tool answers for it."""
    kind = "study" if plan["kind"] == "study" else "backtest"
    rec = {"result_id": rid, "kind": kind, "status": "confirmed", "headline": headline, "plan": plan, "parts": [], "created": "2026-12-24T07:00:00+00:00", "figures": figures, "question": "q", "reading": "r"}
    (folder / f"{rid}.json").write_text(json.dumps(rec))
    (folder / f"{rid}.head.json").write_text(json.dumps({k: rec[k] for k in ("result_id", "kind", "status", "headline", "created", "question", "reading")}))
    return {"result_id": rid, "status": "confirmed", "headline": headline, "figures": figures}


@pytest.fixture
def two_runs(talk, tmp_settings):  # noqa: F811
    """A conversation as the owner has them: a backtest, then "Same trade, but exit at 11:00", in which the commission was changed too."""
    folder = tmp_settings / "plan_results"
    later = json.loads(json.dumps(PLANS["call"]))
    later["exits"]["time"]["clock"], later["costs"]["commission_per_contract"] = "11:00", 0.35
    a = _keep(folder, FIRST, PLANS["call"], "SPY, 250 trades, net loss of $9,835.44.", net_pnl=-9835.44, trades=250)
    b = _keep(folder, AT_ELEVEN, later, "SPY, 250 trades, net loss of $3,909.04.", net_pnl=-3909.04, trades=250)
    talk({"calls": [["run_backtest", {"plan": {}}, a]], "say": "It lost $9,835.44 over 250 trades."}, {"calls": [["run_backtest", {"plan": {}}, b]], "say": "Closing at 11:00 it lost $3,909.04."})
    sid = CC.start("Buy a same-day SPY call at the money at 10:00 and sell it at 15:30")["conversation"]
    wait(sid)
    CC.start("Same trade, but exit at 11:00", sid)
    wait(sid)
    return sid


def test_a_turn_keeps_what_its_result_changed_also_what_nobody_asked_for(two_runs):
    one, two = CC.conversation(two_runs)["turns"]
    assert one["changes"] == [] and one["rests_on"] == [] and one["figures_rule"] == 3
    assert two["changes"] == [{"id": AT_ELEVEN, "from": FIRST, "changes": ["close at 15:30 → 11:00", "commission $0.70 → $0.35 a contract"], "also": []}]


@pytest.mark.parametrize("words,needs", [
    ("Why?", (f"2. {AT_ELEVEN}, question 2", "net loss of $3,909.04")),
    ("Same but QQQ", (AT_ELEVEN, "`get_result` reads one again, with its plan")),
    ("Undo that change", (f"1. {FIRST}, question 1", "Changed from result 1: close at 15:30 → 11:00; commission $0.70 → $0.35 a contract; nothing else.", "net loss of $9,835.44")),
    ("Compare this with my first run", (f"1. {FIRST}, question 1", f"2. {AT_ELEVEN}, question 2", "nothing listed here needs to be run again")),
    ("Which days did that?", (AT_ELEVEN,)),
])
def test_every_follow_up_is_sent_with_what_it_is_about(talk, two_runs, words, needs):
    """The assistant has the ids, the headlines and what changed in front of it, so none of these needs a search or a new run. The
    question itself is passed on as it was typed."""
    CC.start(words, two_runs)
    assert wait(two_runs)["turns"][2]["status"] == "done"
    said = talk.asked()[2]["said"]
    for fact in needs:
        assert fact in said, fact
    assert said.endswith(f"The user now asks:\n{words}") and len(said) < 1_500


def test_the_assistant_is_told_which_follow_ups_need_no_new_run():
    told = CC.RESEARCH_PROMPT
    for part in ('the user\'s own words come after the line "The user now asks:"', '"Why?", "which days did that?" and "compare this with my first run" need no new run',
                 '"Undo that change" is the result before the change', "do not run it again", "`changed_from_previous`", "If it names a part you were not asked to change, correct the plan and run it again",
                 "You have seen no chart, only numbers"):
        assert part in told, part
    assert "charts and tables that the application draws" not in told and "under your answer" not in told, "the page no longer draws charts above or below an answer"


def test_the_first_question_of_a_conversation_is_sent_as_it_was_typed(talk):
    talk({"say": "Yes."})
    sid = CC.start("Does the first candle predict the day?")["conversation"]
    wait(sid)
    CC.start("And on Fridays?", sid)
    wait(sid)
    assert [a["said"] for a in talk.asked()] == ["Does the first candle predict the day?", "And on Fridays?"], "with no result there is nothing to add"


def test_an_answer_that_only_read_earlier_results_names_them(talk, two_runs):
    """"Which days did that?" and "compare this with my first run" calculate nothing: before, such a turn named no result at all."""
    trades = {"result_id": AT_ELEVEN, "total": 250, "trades": [{"date": "2025-04-09", "net_pnl": -512.4}, {"date": "2025-06-12", "net_pnl": -498.1}]}
    both = {"results": [{"result_id": FIRST}, {"result_id": AT_ELEVEN}], "figures": {"net_pnl": [-9835.44, -3909.04]}}
    talk({"calls": [["get_trades", {"result_id": AT_ELEVEN, "which": "worst"}, trades]], "say": "The worst day was 9 April 2025, -$512.40."},
         {"calls": [["compare_results", {"result_ids": [FIRST, AT_ELEVEN]}, both], ["get_result", {"result_id": "f" * 12}, "There is no stored result."]], "say": "It lost $3,909.04 instead of $9,835.44."},
         {"say": "In short: 250 trades and a loss of $9,835.44 when it was held to 15:30."})
    CC.start("Which days did that?", two_runs)
    t = wait(two_runs)["turns"][2]
    assert t["results"] == [] and t["rests_on"] == [AT_ELEVEN] and t["changes"] == []
    assert t["figures_check"] == {"checked": 2, "not_found": [], "in": [{"id": AT_ELEVEN, "figures": ["9 April 2025", "-$512.40"]}]}
    CC.start("Compare this with my first run", two_runs)
    t = wait(two_runs)["turns"][3]
    assert t["rests_on"] == [FIRST, AT_ELEVEN], "a read that failed is not named"
    CC.start("Say that shorter", two_runs)
    t = wait(two_runs)["turns"][4]
    assert t["steps"] == [] and t["rests_on"] == [FIRST], "nothing was read: the result that holds its figures"


def test_a_question_asked_from_a_results_page_is_compared_with_that_result(talk, tmp_settings):  # noqa: F811
    folder = tmp_settings / "plan_results"
    _keep(folder, FIRST, PLANS["call"], "SPY, net loss of $9,835.44.", net_pnl=-9835.44)
    other = json.loads(json.dumps(PLANS["call"]))
    other["symbol"] = "QQQ"
    talk({"calls": [["get_result", {"result_id": FIRST}, {"result_id": FIRST, "figures": {"net_pnl": -9835.44}}], ["run_backtest", {}, _keep(folder, QQQ, other, "QQQ, net profit of $12.", net_pnl=12.0)]],
          "say": "On QQQ it made $12, where SPY lost $9,835.44."}, {})
    sid = CC.start(f'About result {FIRST} ("Buy a same-day SPY call"): same but QQQ')["conversation"]
    t = wait(sid)["turns"][0]
    assert t["results"] == [QQQ] and t["rests_on"] == [FIRST] and t["changes"] == [{"id": QQQ, "from": FIRST, "changes": ["symbol SPY → QQQ"], "also": []}]
    CC.start("Undo that change", sid)
    wait(sid)
    said = talk.asked()[1]["said"]
    assert f"1. {FIRST}, question 1" in said and f"2. {QQQ}, question 1" in said and "Changed from result 1: symbol SPY → QQQ; nothing else." in said


def test_several_backtests_of_one_answer_stand_in_the_order_they_were_asked_for(talk, tmp_settings):  # noqa: F811
    """The page finds them as they are stored, which is the order in which they were finished."""
    folder = tmp_settings / "plan_results"
    runs = [_keep(folder, rid, PLANS["call"], "h", net_pnl=float(i)) for i, rid in enumerate((QQQ, FIRST, AT_ELEVEN))]
    talk({"calls": [["run_study", {}, _keep(folder, CLOSES, PLANS["study"], "h", percent=50.0)], ["run_backtests", {"plans": [{}, {}, {}]}, {"results": runs}]], "say": "Three."})
    sid = CC.start("Three exits side by side")["conversation"]
    assert wait(sid)["turns"][0]["results"] == [CLOSES, QQQ, FIRST, AT_ELEVEN]


def test_a_backtest_that_was_already_stored_keeps_its_place_among_those_that_were_asked_for_with_it(talk, tmp_settings):  # noqa: F811
    """Five slippage settings, of which 3% had been run before: it is given again, and stands third, not last."""
    folder = tmp_settings / "plan_results"
    old, a, b = _keep(folder, FIRST, PLANS["call"], "h", net_pnl=1.0), _keep(folder, QQQ, PLANS["call"], "h", net_pnl=2.0), _keep(folder, AT_ELEVEN, PLANS["call"], "h", net_pnl=3.0)
    for rid in (QQQ, AT_ELEVEN):  # the two that are new are found by the watcher before the tool has answered
        head = json.loads((folder / f"{rid}.head.json").read_text())
        (folder / f"{rid}.head.json").write_text(json.dumps({**head, "created": "2099-01-01T00:00:00+00:00", "origin": {"conversation": "?", "batch": {"id": "b", "index": 0, "of": 3}}}))
    named = [{**x, "label": f"{n}% slippage"} for x, n in ((a, 1), (old, 3), (b, 5))]
    talk({"waits": [1.6], "calls": [["run_backtests", {"plans": [{}, {}, {}]}, {"results": [*named, {"label": "7% slippage", "result_id": None, "error": {"message": "no"}}]}]], "say": "Three."})
    sid = CC.start("Three settings")["conversation"]
    for rid in (QQQ, AT_ELEVEN):
        p = folder / f"{rid}.head.json"
        p.write_text(p.read_text().replace('"conversation": "?"', f'"conversation": "{sid}"'))
    t = wait(sid)["turns"][0]
    assert t["results"] == [QQQ, FIRST, AT_ELEVEN]
    assert t["labels"] == {QQQ: "1% slippage", FIRST: "3% slippage", AT_ELEVEN: "5% slippage"}, "the one that was stored before has its name of this question too"


def test_a_result_of_the_question_before_is_not_taken_for_one_of_this_question(talk, tmp_settings):  # noqa: F811
    """It was stored in the very second in which the next question was asked: what was only read is no result of this turn."""
    folder = tmp_settings / "plan_results"
    a = _keep(folder, FIRST, PLANS["call"], "h", net_pnl=-9835.44)
    talk({"calls": [["run_backtest", {}, a]], "say": "It lost."}, {"waits": [1.6], "calls": [["get_result", {"result_id": FIRST}, a]], "say": "It lost $9,835.44."})
    sid = CC.start("Buy a call")["conversation"]
    wait(sid)
    head = json.loads((folder / f"{FIRST}.head.json").read_text())
    (folder / f"{FIRST}.head.json").write_text(json.dumps({**head, "created": "2099-01-01T00:00:00+00:00", "origin": {"conversation": sid}}))
    CC.start("Why?", sid)
    t = wait(sid)["turns"][1]
    assert t["results"] == [] and t["rests_on"] == [FIRST] and t["changes"] == []


def test_what_cannot_be_worked_out_about_a_turn_never_costs_the_answer(talk, two_runs, monkeypatch):
    from strata.plan import followup as FU

    def broken(*a, **k):
        raise RuntimeError("no")
    for name in ("listing", "turn_changes", "stored"):
        monkeypatch.setattr(FU, name, broken)
    talk({"calls": [["get_result", {"result_id": FIRST}, {"result_id": FIRST, "figures": {"net_pnl": -9835.44}}]], "say": "It lost $9,835.44."})
    CC.start("Why?", two_runs)
    t = wait(two_runs)["turns"][2]
    assert t["status"] == "done" and t["error"] is None and t["rests_on"] == [FIRST] and talk.asked()[2]["said"] == "Why?"


# ------------------------------------------------------------------------------------------------ long answers of the tools (C2)
def test_a_long_answer_of_a_tool_is_sent_once_and_read_whole(talk):
    pytest.importorskip("mcp")
    import anyio
    from mcp import Client

    from strata import mcp_server as M

    class Kit:
        def call(self, name, args):
            return {"result_id": FIRST, "trades": [{"date": "2025-01-02", "net_pnl": i + 0.25} for i in range(args["limit"])]}

    async def go():
        async with Client(M.make_server(Kit())) as c:
            return [await c.call_tool("get_trades", {"result_id": FIRST, "limit": n}) for n in (5, 1_000)]
    short, long = anyio.run(go)
    assert short.structured_content == json.loads(short.content[0].text) and not short.is_error
    assert long.structured_content is None and len(json.loads(long.content[0].text)["trades"]) == 1_000, "once, and complete"
    talk({})
    wait(CC.start("How often does SPY close above its open?")["conversation"])
    assert "MAX_MCP_OUTPUT_TOKENS" in talk.asked()[0]["env"]
