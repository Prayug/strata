"""The figures check and dates written day first (V13; found by two real turns on the final build, 2026-12-11): an answer that
named the data's last day as "10 December 2026" was told "1 figure in this answer is not in a calculated result ...: 10". The
check already left out a day written after its month ("December 10"); it now leaves out a day written before it, and nothing
else: a count that merely stands near a month's name is still looked for."""
import pytest

from strata.ai import claude_code as cc


def _check(text: str, numbers=()) -> dict:
    pool = cc.new_pool()
    pool["num"] += [float(x) for x in numbers]
    return cc.figures_check(text, pool)


def test_the_real_answer_that_was_flagged():
    text = ("Since 2016, SPY closed higher on the day after a 1%-or-more drop on 167 of 307 occasions. "
            "The data runs from 4 January 2016 to 10 December 2026, which is 2,751 sessions.")
    r = _check(text, [167, 307, 2751])
    assert r["not_found"] == []
    assert r["checked"] == 3  # 167, 307 and 2,751: the day and the years are not figures


@pytest.mark.parametrize("text", [
    "Sample: 66 trading days, 10 September to 11 December 2026.",
    "On 31 Dec it closed lower.",
    "The 21st of March was the worst day.",
    "The four new sessions are 17\u201324 December 2026.",
    "The four new sessions are 17-24 Dec.",
    "From 12 Sept. to 30 Nov there were 66 trading days.",
    "It ran until 30 June and again from 15 July.",
])
def test_a_day_before_a_month_is_not_a_figure(text):
    assert _check(text, [66])["not_found"] == []


@pytest.mark.parametrize("text, flagged", [
    ("It made 15 trades in December.", "15"),
    ("There were 12 Marked sessions.", "12"),          # no month's name
    ("Over 10 Decembers it rose.", "10"),              # a count of Decembers, not a date
    ("It made $10 May be more.", "$10"),               # an amount
    ("It held 2,010 December contracts.", "2,010"),    # a count written with a comma
    ("It won 45 March sessions.", "45"),               # no month has a 45th
    ("A gain of 10.5 December points.", "10.5"),       # a day has no decimals
])
def test_a_number_that_is_not_a_day_is_still_looked_for(text, flagged):
    assert flagged in _check(text)["not_found"]


def test_a_day_that_is_in_the_results_changes_nothing():
    assert _check("Entries on 10 December: 12 trades.", [12])["not_found"] == []
    assert _check("Entries on 10 December: 12 trades.")["not_found"] == ["12"]
