"""V14: the first download of a new library (Data, "Get free price history"). It is the first thing somebody without prices presses, and one part of it that cannot be
had must not take the rest with it: Cboe has only the VIX and came first, so while it did not answer no price of SPY was fetched either. SYNTHETIC answers in the
providers' own form, from a stand-in transport; nothing leaves this Mac."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta

import httpx
import pytest

from strata.core import calendar as cal
from strata.data.providers import sources as S
from strata.data.store import MarketStore
from tests.test_v2_research import tmp_settings  # noqa: F401


def chart(first: date, days: int, step: int | None = None) -> dict:
    """Yahoo's answer: `days` sessions from `first`, one bar each, or one every `step` seconds of the first two hours."""
    stamps = []
    for d in cal.trading_days(first, first + timedelta(days=2 * days + 10))[:days]:
        opens = int(datetime.combine(d, time(9, 30), tzinfo=cal.ET).timestamp())
        stamps += [opens] if step is None else list(range(opens, opens + 7200, step))
    n = len(stamps)
    quote = {"open": [100.0] * n, "high": [101.0] * n, "low": [99.0] * n, "close": [100.5] * n, "volume": [1000] * n}
    return {"chart": {"error": None, "result": [{"timestamp": stamps, "indicators": {"quote": [quote]}, "events": {}}]}}


class Net:
    """Yahoo and Cboe. `down`: hosts nobody reaches; `odd`: symbols answered in a form that is not known; only SPY, QQQ, IWM and the VIX exist."""

    def __init__(self, down=(), odd=()):
        self.down, self.odd, self.asked, self.waited = down, odd, [], 0.0

    def __call__(self, r: httpx.Request) -> httpx.Response:
        host, name = r.url.host, r.url.path.rsplit("/", 1)[-1]
        self.asked.append((host, name))
        if any(d in host for d in self.down):
            raise httpx.ConnectError("[Errno 51] Network is unreachable")
        if "cboe" in host:
            return httpx.Response(200, text="DATE,OPEN,HIGH,LOW,CLOSE\n12/01/2026,15,16,14,15.5\n12/02/2026,15,16,14,15.2\n")
        if name in self.odd:
            return httpx.Response(200, text="<html>Before you continue</html>")
        if name not in ("SPY", "QQQ", "IWM", "^VIX"):
            return httpx.Response(404, json={"chart": {"result": None, "error": {"code": "Not Found", "description": "No data found, symbol may be delisted"}}})
        how = r.url.params["interval"]
        first = datetime.now(cal.ET).date() - timedelta(days=12)
        return httpx.Response(200, json=chart(date(2024, 1, 2), 30) if how == "1d" else chart(first, 3, {"60m": 3600, "5m": 300, "1m": 60}[how]))


@pytest.fixture
def download(tmp_settings, monkeypatch):  # noqa: F811
    def run(symbols, **kw):
        net = Net(**kw)
        monkeypatch.setattr(S, "_client", lambda: httpx.Client(transport=httpx.MockTransport(net)))
        monkeypatch.setattr(S.time, "sleep", lambda s: setattr(net, "waited", net.waited + s))
        return S.quickstart(symbols, store=MarketStore()), net
    return run


def test_everything_answers(download):
    out, _ = download(["SPY", "QQQ"])
    assert out["errors"] == [] and [(s["source"], s["dataset"], sorted(s["symbols"])) for s in out["steps"]] == [
        ("cboe", "vix_daily", ["VIX"]), ("yahoo", "daily", ["QQQ", "SPY"]), ("yahoo", "intraday", ["QQQ", "SPY", "VIX"])]
    assert MarketStore().read_daily("SPY").height == 30 and MarketStore().read_bars("SPY", "1m").height > 0


def test_prices_are_stored_while_cboe_does_not_answer(download):
    out, net = download(["SPY"], down=("cboe",))
    assert out["errors"] == ["Cboe could not be reached, so the VIX is missing"]
    assert MarketStore().read_daily("SPY").height == 30 and net.waited <= 10


def test_a_name_nobody_knows_is_passed_over_and_is_no_symbol_of_the_library(download):
    out, net = download(["SPYY", "SPY"])
    assert out["errors"] == ["Yahoo Finance has no prices under the name SPYY"]
    assert "SPYY" not in MarketStore().symbols() and MarketStore().read_daily("SPY").height == 30
    assert [n for _, n in net.asked].count("SPYY") == 1, "its minutes are not asked for"


def test_without_a_connection_it_ends_with_one_sentence_that_says_what_to_do(download):
    with pytest.raises(S.SourceError) as e:
        download(["SPY", "QQQ", "IWM"], down=("cboe", "yahoo"))
    assert str(e.value) == "Nothing was stored. Cboe and Yahoo Finance could not be reached. Check the internet connection, then press Download again."
    assert MarketStore().symbols() == {}


def test_an_answer_in_another_form_is_named_and_the_others_are_stored(download):
    out, _ = download(["SPY", "QQQ"], odd=("SPY",))
    assert out["errors"] == ["Yahoo Finance gave no usable answer for SPY (it came in another form than before)"]
    assert MarketStore().read_daily("QQQ").height == 30 and "SPY" not in MarketStore().symbols()
