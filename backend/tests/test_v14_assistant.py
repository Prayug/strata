"""V14: an ordinary question and its follow-up work every time.

First part: a typed question is read as one of the ready questions only when it says exactly what that question asks."""
from __future__ import annotations

import importlib.util
import random
import sqlite3

import pytest

from strata.ai import claude_code as CC
from strata.plan import starters as ST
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
    """The older notebook's own routes, with a key and a spending limit from before Claude Code was chosen, and no market data."""
    from fastapi.testclient import TestClient

    from strata.api import settings as S
    from strata.api.app import app
    from strata.core import offline
    for k in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(k, raising=False)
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
