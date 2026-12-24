"""The older notebook holds shares, funds and their options. It used to read NQ as QQQ and ES as SPY, so "does NQ go 40 points up before 20 down?" was
answered with "SPY reached +40 points on 1 of 984 days", under the owner's own words. It says now what it cannot answer, and where that is answered."""
import pytest

from strata.ai import intent as I
from tests.test_v10 import KNOWN, ag, market, session  # noqa: F401


@pytest.mark.parametrize("text", ["How often does NQ close above its open?", "how often does es close green", "Does NQ go 40 points up before 20 down?", "buy MNQ at 9:30",
                                  "and the same on /ES?", "NQZ26: how often does the first hour go up", "What do Nasdaq futures do overnight?", "is the e-mini up more on Mondays"])
def test_a_question_about_a_future_is_not_answered_with_a_fund(ag, text):  # noqa: F811
    out = ag.post(session(), text)
    said = [m for m in out if m["role"] == "assistant"]
    assert len(said) == 1, said
    c = said[0]["content"]
    assert c["declined"] and c["link"] == {"to": "/futures", "label": "Open Futures"} and "The Futures page answers questions about" in c["text"], c
    assert not any(m["kind"] in ("result", "plan", "run") for m in out)


def test_the_same_question_about_the_fund_is_one_press_away_but_never_with_points(ag):  # noqa: F811
    c = ag.post(session(), "How often does NQ close above its open?")[-1]["content"]
    assert c["text"] == ("NQ is the Nasdaq-100 future, and the notebook reads only the prices of shares, funds and their options. The Futures page answers questions about NQ. "
                         "The fund QQQ follows the same index in its own trading hours.")
    assert c["options"] == [{"label": "Ask it about QQQ", "ask": "How often does QQQ close above its open?"}]
    c = ag.post(session(), "Does ES go 40 points up before 20 down?")[-1]["content"]
    assert c["options"] == [] and c["text"].endswith("The fund SPY follows the same index, but a point of ES is not a dollar of SPY.")


@pytest.mark.parametrize("text", ["How often does QQQ close above its open?", "what about the nasdaq", "tesla goes up", "yes", "how often does it close green in the future", "SPY hits its high in the first hour"])
def test_other_questions_are_read_as_before(text):
    assert I.about_a_future(text, KNOWN) is None


def test_a_share_with_these_letters_is_that_share():
    assert I.about_a_future("How often does ES close above its open?", [*KNOWN, "ES"]) is None
    assert I.about_a_future("How often does NQ close above its open?", [*KNOWN, "ES"])["options"]
