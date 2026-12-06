"""V11: the spending limit for hosted models (strata.ai.llm.spend_guard and spent_usd).

Usage is recorded with the application's own function (strata.ai.llm.record_usage) into the test's throw-away database (the
`env` fixture of test_v11_toolagent.py points the application at tmp_path). Whether the provider was called is seen at the
provider's transport: `strata.ai.llm._http` for OpenAI and Ollama, the Anthropic SDK client's `create` for Anthropic. Both are
replaced by recorders here, so no request leaves the machine.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from strata.ai import llm as L
from tests.test_v11_toolagent import env  # noqa: F401 - the agent with a fake toolkit and a throw-away database

OPUS = "claude-opus-5-5"  # priced at US$4 per million input tokens, US$20 per million output tokens


def record(provider: str, model: str, input_tokens: int, output_tokens: int, *, days_ago: float = 0) -> None:
    """One usage row through the application's own recorder; `days_ago` backdates it by fixing the database's clock."""
    from strata.api import db

    class Call(L.LLM):
        pass
    c = Call()
    c.provider, c.model, c.purpose = provider, model, "test"
    real_now = db.now
    if days_ago:
        when = (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat(timespec="seconds")
        db.now = lambda: when
    try:
        L.record_usage(c, input_tokens, output_tokens)
    finally:
        db.now = real_now


@pytest.fixture
def transport(monkeypatch):
    """Records every OpenAI / Ollama request and answers it with an empty reply."""
    calls: list[str] = []

    def fake_http(method, url, **k):
        calls.append(url)
        if "/api/chat" in url:
            return {"message": {"content": "{}"}, "prompt_eval_count": 1, "eval_count": 1}
        return {"choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}}
    monkeypatch.setattr(L, "_http", fake_http)
    return calls


def _set(limit):
    from strata.api.settings import set_setting
    set_setting("llm.spend_limit_usd", limit)


# ----------------------------------------------------------------------------- (a) a used-up limit refuses, and nothing is sent
def test_a_used_up_limit_refuses_at_the_guard_and_the_provider_is_not_called(env, transport):
    calls = transport
    _set(4)
    record("anthropic", OPUS, 1_000_000, 0)  # exactly US$4.00: "at" the limit
    assert L.spent_usd()["usd"] == pytest.approx(4.0)
    m = L.OpenAICompat("openai", "https://api.openai.com/v1", "sk-test-not-a-real-key", "gpt-4.1-mini")
    with pytest.raises(L.LLMError, match="used up") as e:
        L.spend_guard(m)
    assert "$4.00 of $4.00" in str(e.value) and "OpenAI was not called" in str(e.value)
    with pytest.raises(L.LLMError, match="used up"):
        m.text("s", [{"role": "user", "content": "hi"}])
    assert calls == []
    record("anthropic", OPUS, 0, 100_000)  # US$2 more: above the limit
    with pytest.raises(L.LLMError, match=r"used up \(about \$6\.00 of \$4\.00"):
        L.spend_guard(m)


def test_a_used_up_limit_refuses_through_the_research_agent_openai(env, transport, monkeypatch):
    from strata.api.settings import set_setting
    calls = transport
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-a-real-key-000")
    set_setting("llm.provider", "openai")
    _set(4)
    record("anthropic", OPUS, 1_000_000, 0)
    e = env.agent.post(env.sid(), "how often does SPY close above the open")[-1]
    assert e["kind"] == "error" and "spending limit for hosted models is used up" in e["content"]["text"]
    assert calls == [] and env.kit.calls == []


def test_a_used_up_limit_refuses_through_the_research_agent_anthropic(env, monkeypatch):
    import anthropic
    from strata.api.settings import set_setting
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-not-a-real-key-000")
    set_setting("llm.provider", "anthropic")
    _set(4)
    record("anthropic", OPUS, 1_000_000, 0)
    # the client is built before the guard runs (that is harmless: building it sends nothing); every request it could send is recorded
    sent: list = []

    class Messages:
        def create(self, *a, **k):
            sent.append(k)
            raise AssertionError("a request was sent to Anthropic")

    class Client:
        def __init__(self, *a, **k):
            self.messages = Messages()
            self.beta = type("Beta", (), {"messages": Messages()})()
    monkeypatch.setattr(anthropic, "Anthropic", Client)
    e = env.agent.post(env.sid(), "how often does SPY close above the open")[-1]
    assert e["kind"] == "error" and "spending limit for hosted models is used up" in e["content"]["text"] and "Anthropic Claude was not called" in e["content"]["text"]
    assert sent == [] and env.kit.calls == []


# ----------------------------------------------------------------------------- (b) under the limit the call goes through
def test_usage_under_the_limit_lets_the_call_through(env, transport, monkeypatch):
    from strata.api.settings import set_setting
    calls = transport
    _set(5)
    record("anthropic", OPUS, 1_000_000, 0)  # US$4 of US$5
    m = L.OpenAICompat("openai", "https://api.openai.com/v1", "sk-test-not-a-real-key", "gpt-4.1-mini")
    L.spend_guard(m)
    assert m.text("s", [{"role": "user", "content": "hi"}]) == "{}" and len(calls) == 1
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-a-real-key-000")
    set_setting("llm.provider", "openai")
    out = env.agent.post(env.sid(), "how often does SPY close above the open")
    assert len(calls) >= 2, "the research agent sent its request to the provider"
    assert not any("used up" in str((x.get("content") or {}).get("text", "")) for x in out if isinstance(x.get("content"), dict))


# ----------------------------------------------------------------------------- (c) a local model is never refused
@pytest.mark.parametrize("limit", [0, 4])
def test_a_local_model_is_never_refused(env, transport, limit):
    calls = transport
    _set(limit)
    record("anthropic", OPUS, 10_000_000, 0)  # US$40, far above either limit
    m = L.Ollama("http://127.0.0.1:11434", "qwen3:8b")
    L.spend_guard(m)
    assert m.text("s", [{"role": "user", "content": "hi"}]) == "{}" and len(calls) == 1
    record("ollama", "qwen3:8b", 50_000_000, 50_000_000)
    assert L.spent_usd()["usd"] == pytest.approx(40.0), "local usage costs nothing"


# ----------------------------------------------------------------------------- (d) an unpriced hosted model
def test_a_hosted_model_without_a_price_is_costed_high_and_named(env):
    _set(1000)
    record("openai", "gpt-not-in-the-table", 1_000_000, 1_000_000)
    record("anthropic", OPUS, 1_000_000, 0)
    s = L.spent_usd()
    assert L.price("openai", "gpt-not-in-the-table") == (L.UNKNOWN_PRICE, False)
    assert s["usd"] == pytest.approx(L.UNKNOWN_PRICE[0] + L.UNKNOWN_PRICE[1] + 4.0)
    assert s["unpriced_models"] == ["openai:gpt-not-in-the-table"] and s["limit"] == 1000 and s["days"] == 30
    # "on the high side" (the claim Settings repeats): the unknown price is at least every listed price, input and output
    assert L.PRICES, "the price table is not empty"
    for key, (inp, outp) in L.PRICES.items():
        assert L.UNKNOWN_PRICE[0] >= inp and L.UNKNOWN_PRICE[1] >= outp, f"UNKNOWN_PRICE is below the listed price of {key}"


# ----------------------------------------------------------------------------- (e) only the last 30 days count
def test_usage_older_than_30_days_does_not_count(env, transport):
    calls = transport
    _set(4)
    record("anthropic", OPUS, 10_000_000, 0, days_ago=31)  # US$40, 31 days ago
    record("openai", "gpt-not-in-the-table", 1_000_000, 0, days_ago=45)
    record("anthropic", OPUS, 500_000, 0, days_ago=29)  # US$2, inside the window
    s = L.spent_usd()
    assert s["usd"] == pytest.approx(2.0) and s["unpriced_models"] == []
    m = L.OpenAICompat("openai", "https://api.openai.com/v1", "sk-test-not-a-real-key", "gpt-4.1-mini")
    L.spend_guard(m)
    m.text("s", [{"role": "user", "content": "hi"}])
    assert len(calls) == 1


# ----------------------------------------------------------------------------- (f) an unreadable record of use fails closed
# V11, after the evaluation: when the record of use could not be read, spent_usd counted it as $0 and the guard let hosted
# calls through. The amount is now unknown (usd None) and every hosted call is refused; a local model is still never refused.
def _locked(*a, **k):
    import sqlite3
    raise sqlite3.OperationalError("database is locked")


@pytest.mark.parametrize("how", ["locked", "bad row"])
def test_an_unreadable_record_of_use_refuses_a_hosted_call(env, transport, monkeypatch, how):
    from strata.api import db
    calls = transport
    _set(4)
    record("anthropic", OPUS, 1_000_000, 0)
    if how == "locked":
        monkeypatch.setattr(db, "usage_summary", _locked)
    else:  # any other error while the record is read: a token count that is not a number
        monkeypatch.setattr(db, "usage_summary", lambda days=30: {"rows": [{"provider": "openai", "model": "gpt-4.1-mini", "input_tokens": "many", "output_tokens": 0}]})
    s = L.spent_usd()
    assert s["usd"] is None and s["limit"] == 4.0 and s["days"] == 30 and "could not be read" in s["error"]
    m = L.OpenAICompat("openai", "https://api.openai.com/v1", "sk-test-not-a-real-key", "gpt-4.1-mini")
    with pytest.raises(L.LLMError, match="could not be read") as e:
        L.spend_guard(m)
    assert "OpenAI was not called" in str(e.value) and "$0.00" not in str(e.value)
    with pytest.raises(L.LLMError, match="could not be read"):
        m.text("s", [{"role": "user", "content": "hi"}])
    assert calls == []
    # what Settings is given (GET /api/settings: llm.spend) says the same: no amount, not $0
    assert L.status()["spend"]["usd"] is None
    # a local model is still never refused
    local = L.Ollama("http://127.0.0.1:11434", "qwen3:8b")
    L.spend_guard(local)
    assert local.text("s", [{"role": "user", "content": "hi"}]) == "{}" and len(calls) == 1


def test_an_unreadable_record_with_no_limit_still_says_no_limit(env, transport, monkeypatch):
    from strata.api import db
    _set(0)
    monkeypatch.setattr(db, "usage_summary", _locked)
    m = L.OpenAICompat("openai", "https://api.openai.com/v1", "sk-test-not-a-real-key", "gpt-4.1-mini")
    with pytest.raises(L.LLMError, match="no spending limit is set"):
        L.spend_guard(m)
    assert transport == []


# ----------------------------------------------------------------------------- (g) the limit is compared in whole cents
# V11, after the evaluation: Settings shows the limit in cents. A limit that is not a whole number of cents (saved through the
# API, for example) is rounded to cents once, and the guard and the figure Settings is given use that same value, so the page
# cannot show "$0.00 of $0.00" or "$4.00 of $4.00" while calls are still allowed.
@pytest.mark.parametrize("limit, cents", [(0.004, 0.0), (4.005, 4.0), (4.004, 4.0), (4.006, 4.01), (12.5, 12.5)])
def test_the_guard_and_the_display_use_the_same_limit_in_cents(env, transport, limit, cents):
    _set(limit)
    s = L.spent_usd()
    assert s["limit"] == cents and L.status()["spend"]["limit"] == cents
    m = L.OpenAICompat("openai", "https://api.openai.com/v1", "sk-test-not-a-real-key", "gpt-4.1-mini")
    if cents == 0:
        with pytest.raises(L.LLMError, match="no spending limit is set"):
            L.spend_guard(m)
        return
    L.spend_guard(m)  # nothing used: allowed
    # just below the limit in cents: allowed; at it: refused, with the same figure Settings shows
    record("anthropic", OPUS, int(round((cents - 0.004) * 250_000)), 0)  # US$4 per million input tokens
    assert L.spent_usd()["usd"] < cents
    L.spend_guard(m)
    record("anthropic", OPUS, 2_000, 0)  # US$0.008 more: at or above the limit in cents
    with pytest.raises(L.LLMError, match=rf"used up \(about \$[0-9.,]+ of \${cents:,.2f} in"):
        L.spend_guard(m)
    assert transport == []


# ----------------------------------------------------------------------------- (h) no value of a setting can open the limit
# V11, after the evaluation: llm.prices and llm.spend_limit_usd are stored as given (PUT /api/settings does not check them).
# A NaN price made the amount spent NaN; "NaN >= limit" is false, so every hosted call went through while Settings said hosted
# models were not called. An infinite limit let every call through while Settings, given it as null, said no limit was set.
# Each such value now fails closed, at three places in turn: the price, the amount spent, and the guard.
NAN, INF = float("nan"), float("inf")
BAD_PRICES = [["nan", "nan"], [NAN, NAN], ["inf", "inf"], [INF, 0], [0, "Infinity"], [-4, -20], ["-4", "-20"], [4, -1],
              ["1e999", 20], [10 ** 400, 20], "4,20", [4], [4, 20, 1], {"in": 4, "out": 20}, None, [True, False], [True, 20], [4, False]]


def _prices(entries: dict):
    from strata.api.settings import set_setting
    set_setting("llm.prices", entries)


@pytest.mark.parametrize("bad", BAD_PRICES, ids=lambda v: repr(v).replace(repr(10 ** 400), "10**400"))
def test_a_price_that_is_not_a_finite_number_of_zero_or_more_is_not_used(env, transport, bad):
    calls = transport
    _set(5)
    record("anthropic", OPUS, 1_000_000, 100_000)  # US$4 + US$2 at the listed price
    record("openai", "gpt-not-in-the-table", 100_000, 0)  # US$1.50 at UNKNOWN_PRICE
    _prices({f"anthropic:{OPUS}": bad, "openai:gpt-not-in-the-table": bad})
    # (a) the entry is not used, and is not set aside without notice (V11, after the evaluation): each model with an unusable
    # entry is costed at the larger of its listed price and UNKNOWN_PRICE, never below its cost without the entry, and is
    # named among the models without a usable price
    assert L.price("anthropic", OPUS) == (L.UNKNOWN_PRICE, False)
    assert L.price("openai", "gpt-not-in-the-table") == (L.UNKNOWN_PRICE, False)
    assert L.price("anthropic", "claude-sonnet-5-5") == (L.PRICES["anthropic:claude-sonnet-5-5"], True), "a model with no entry is unchanged"
    s = L.spent_usd()
    assert s["usd"] == pytest.approx(24.0)  # US$15 + US$7.50 for the listed model at UNKNOWN_PRICE, US$1.50 for the other
    assert s["unpriced_models"] == [f"anthropic:{OPUS}", "openai:gpt-not-in-the-table"] and "error" not in s
    assert L.status()["spend"]["unpriced_models"] == s["unpriced_models"]
    m = L.OpenAICompat("openai", "https://api.openai.com/v1", "sk-test-not-a-real-key", "gpt-4.1-mini")
    with pytest.raises(L.LLMError, match=r"used up \(about \$24\.00 of \$5\.00"):
        L.spend_guard(m)
    with pytest.raises(L.LLMError, match="used up"):
        m.text("s", [{"role": "user", "content": "hi"}])
    assert calls == []


def test_an_unusable_entry_never_costs_a_model_below_its_listed_price(env, transport, monkeypatch):
    # (a) element by element: a listed price above UNKNOWN_PRICE (input or output) is kept, the other side is raised to it
    monkeypatch.setitem(L.PRICES, "anthropic:dear", (20.0, 10.0))
    _prices({"anthropic:dear": [NAN, 1]})
    assert L.price("anthropic", "dear") == ((20.0, L.UNKNOWN_PRICE[1]), False)
    assert L.cost_usd("anthropic", "dear", 1_000_000, 1_000_000) == pytest.approx(20.0 + L.UNKNOWN_PRICE[1])
    _set(5)
    record("anthropic", "dear", 1_000, 0)
    assert L.spent_usd()["unpriced_models"] == ["anthropic:dear"]
    # the output side on its own: a listed output price above UNKNOWN_PRICE's is kept, and the input side is raised
    monkeypatch.setitem(L.PRICES, "anthropic:dear-out", (1.0, 90.0))
    _prices({"anthropic:dear-out": [1, NAN]})
    assert L.price("anthropic", "dear-out") == ((L.UNKNOWN_PRICE[0], 90.0), False)
    assert L.cost_usd("anthropic", "dear-out", 1_000_000, 1_000_000) == pytest.approx(L.UNKNOWN_PRICE[0] + 90.0)


UNREADABLE = ["not json", "{", "[4, 20]", [4, 20], 7, "7", True, '"text"', "NaN", "[" * 100_000,
              '{"anthropic:claude-opus-5-5": [100, 500],}',  # a trailing comma
              # JSON that Python's parser refuses, next to a valid entry far above UNKNOWN_PRICE: an integer of 5,001 digits
              '{"anthropic:claude-opus-5-5": [100, 500], "openai:other": [1' + "0" * 5000 + ", 1]}"]


@pytest.mark.parametrize("whole", UNREADABLE, ids=lambda v: repr(v)[:24])
def test_a_stored_table_of_prices_that_cannot_be_read_refuses_every_hosted_call(env, transport, whole):
    # a table is stored and cannot be read as {"provider:model": [input, output]}. It used to be set aside without notice, so a
    # call the user's own stored price would have refused went through at the listed price. Costing every model high is not
    # enough either: the price the user stored may be higher still. The amount cannot be worked out, so nothing is called.
    calls = transport
    _set(5)
    m = L.OpenAICompat("openai", "https://api.openai.com/v1", "sk-test-not-a-real-key", "gpt-4.1-mini")
    L.spend_guard(m)  # a limit is set and nothing is used: the call may go
    _prices(whole)
    for used in (False, True):  # with no use recorded, and with some
        if used:
            record("anthropic", OPUS, 1_000, 0)
        s = L.spent_usd()
        assert s["usd"] is None and s["error"] == L.PRICES_UNREADABLE and s["unpriced_models"] == [], s
        assert L.status()["spend"] == s
        with pytest.raises(L.LLMError) as e:
            L.spend_guard(m)
        assert str(e.value) == ("the stored prices for hosted models (the setting llm.prices) could not be read, so the amount spent cannot be worked out and "
                                "OpenAI was not called (correct or remove that setting; a local model needs no limit)")
        with pytest.raises(L.LLMError, match="could not be read"):
            m.text("s", [{"role": "user", "content": "hi"}])
        assert calls == []
    # a cost shown beside a turn is still never below the listed price, and a local model is neither costed nor refused
    assert L.price("anthropic", OPUS) == (L.UNKNOWN_PRICE, False)
    assert L.price("ollama", "qwen3:8b") == ((0.0, 0.0), True)
    local = L.Ollama("http://127.0.0.1:11434", "qwen3:8b")
    L.spend_guard(local)
    assert local.text("s", [{"role": "user", "content": "hi"}]) == "{}" and len(calls) == 1
    # removing the setting ends it
    _prices(None)
    assert L.spent_usd()["usd"] == pytest.approx(0.004) and "error" not in L.spent_usd()
    L.spend_guard(m)


@pytest.mark.parametrize("absent", ["", "   ", None, "null", {}, "{}"], ids=repr)
def test_a_prices_setting_that_is_absent_or_empty_changes_no_price(env, transport, absent):
    _set(5)
    record("anthropic", OPUS, 1_000_000, 0)
    _prices(absent)
    assert L.price("anthropic", OPUS) == (L.PRICES[f"anthropic:{OPUS}"], True)
    assert L.price("openai", "gpt-not-in-the-table") == (L.UNKNOWN_PRICE, False)
    s = L.spent_usd()
    assert s["usd"] == pytest.approx(4.0) and s["unpriced_models"] == []
    L.spend_guard(L.OpenAICompat("openai", "https://api.openai.com/v1", "sk-test-not-a-real-key", "gpt-4.1-mini"))


@pytest.mark.parametrize("as_text", [False, True], ids=["stored as a table", "stored as text that holds the table"])
def test_a_valid_custom_price_is_still_used(env, transport, as_text):
    import json
    _set(5)
    record("anthropic", OPUS, 1_000_000, 0)
    table = {f"anthropic:{OPUS}": ["1", 0], "openai:gpt-x": [0.5, 2]}
    _prices(json.dumps(table) if as_text else table)
    assert L.price("anthropic", OPUS) == ((1.0, 0.0), True) and L.price("openai", "gpt-x") == ((0.5, 2.0), True)
    assert L.spent_usd()["usd"] == pytest.approx(1.0)
    L.spend_guard(L.OpenAICompat("openai", "https://api.openai.com/v1", "sk-test-not-a-real-key", "gpt-4.1-mini"))


@pytest.mark.parametrize("cost", [NAN, INF, -INF, -8.0], ids=repr)
def test_an_amount_spent_that_is_not_a_finite_number_of_zero_or_more_is_unreadable(env, transport, monkeypatch, cost):
    # (b) whatever the price table gives, a cost or total that cannot be a true amount is not reported as one
    calls = transport
    _set(4)
    record("anthropic", OPUS, 1_000_000, 0)
    monkeypatch.setattr(L, "price", lambda provider, model: ((cost, cost), True) if provider in L.HOSTED else ((0.0, 0.0), True))
    s = L.spent_usd()
    assert s["usd"] is None and "could not be read" in s["error"] and s["limit"] == 4.0
    assert L.status()["spend"]["usd"] is None  # what Settings is given: no amount, so its line says calls are refused
    m = L.OpenAICompat("openai", "https://api.openai.com/v1", "sk-test-not-a-real-key", "gpt-4.1-mini")
    with pytest.raises(L.LLMError, match="could not be read"):
        L.spend_guard(m)
    assert calls == []


def test_a_negative_cost_cannot_offset_another(env, transport, monkeypatch):
    # (b) one row with a negative cost makes the amount unreadable, even when the total would still be zero or more
    from strata.api import db
    _set(4)
    monkeypatch.setattr(db, "usage_summary", lambda days=30: {"rows": [
        {"provider": "anthropic", "model": OPUS, "input_tokens": 2_000_000, "output_tokens": 0},
        {"provider": "anthropic", "model": OPUS, "input_tokens": -1_000_000, "output_tokens": 0}]})
    assert L.spent_usd()["usd"] is None
    with pytest.raises(L.LLMError, match="could not be read"):
        L.spend_guard(L.OpenAICompat("openai", "https://api.openai.com/v1", "sk-test-not-a-real-key", "gpt-4.1-mini"))
    assert transport == []


@pytest.mark.parametrize("used", [NAN, INF, -1.0, "8", True], ids=repr)
def test_the_guard_refuses_an_amount_that_is_not_a_finite_number_of_zero_or_more(env, transport, monkeypatch, used):
    # (c) the guard does not rely on spent_usd alone
    _set(4)
    monkeypatch.setattr(L, "spent_usd", lambda days=30: {"usd": used, "days": 30, "limit": 4.0, "unpriced_models": []})
    m = L.OpenAICompat("openai", "https://api.openai.com/v1", "sk-test-not-a-real-key", "gpt-4.1-mini")
    with pytest.raises(L.LLMError, match="could not be read"):
        L.spend_guard(m)
    with pytest.raises(L.LLMError, match="could not be read"):
        m.text("s", [{"role": "user", "content": "hi"}])
    assert transport == []


@pytest.mark.parametrize("limit", ["inf", "1e999", INF, "Infinity", "nan", NAN, -INF, 10 ** 400, -5, "-5", "abc"],
                         ids=lambda v: "10**400" if v == 10 ** 400 else repr(v))
def test_a_limit_that_is_not_a_finite_positive_number_counts_as_no_limit(env, transport, limit):
    calls = transport
    _set(limit)
    record("anthropic", OPUS, 500_000, 0)  # US$2
    assert L.spend_limit() == 0.0
    s = L.spent_usd()
    assert s["limit"] == 0.0 and L.status()["spend"]["limit"] == 0.0 and s["usd"] == pytest.approx(2.0)
    m = L.OpenAICompat("openai", "https://api.openai.com/v1", "sk-test-not-a-real-key", "gpt-4.1-mini")
    with pytest.raises(L.LLMError, match="no spending limit is set"):
        L.spend_guard(m)
    with pytest.raises(L.LLMError, match="no spending limit is set"):
        m.text("s", [{"role": "user", "content": "hi"}])
    assert calls == []
    # what the page is sent (results.dumps, as GET /api/settings sends it) says the same: a limit of 0, not null
    import json
    from strata.api.results import dumps
    assert json.loads(dumps(L.status()["spend"]))["limit"] == 0


def test_a_total_that_overflows_is_unreadable(env, transport, monkeypatch):
    # (b) each cost is finite and positive, but their sum is not a finite number
    from strata.api import db
    _set(4)
    monkeypatch.setattr(L, "cost_usd", lambda provider, model, input_tokens, output_tokens: 1e308)
    monkeypatch.setattr(db, "usage_summary", lambda days=30: {"rows": [
        {"provider": "anthropic", "model": OPUS, "input_tokens": 1_000_000, "output_tokens": 0},
        {"provider": "openai", "model": "gpt-4.1-mini", "input_tokens": 1_000_000, "output_tokens": 0}]})
    assert L.spent_usd()["usd"] is None
    with pytest.raises(L.LLMError, match="could not be read"):
        L.spend_guard(L.OpenAICompat("openai", "https://api.openai.com/v1", "sk-test-not-a-real-key", "gpt-4.1-mini"))
    assert transport == []
