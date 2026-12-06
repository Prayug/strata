"""A probe, not a test of the suite: what the spending guard does with a stored price, limit or table of prices that cannot be
used, and with a record of use that cannot be read. It asserts nothing about which way it goes; it prints what happened, and
was run once against the code as evaluated and once against the code as it is now
(docs/v11_evidence/post_evaluation/reproductions.md, part 7). The last probe, of the record of use, was added on 2026-12-06
after the report's statements were checked against their sources, and was run the same way.

How it is run: from the `backend` folder of the tree under test, with the test files of now in `tests/` (it borrows their
fixtures: a throw-away database, a recorder in place of each provider's transport), as
`python -B -m pytest -p no:warnings -q -o addopts= -p no:cacheprovider -s <this file>`. The key it gives the model is a
made-up text; nothing leaves the machine."""
import pytest

from strata.ai import llm as L
from tests.test_v11_spend import INF, NAN, OPUS, _set, record, transport  # noqa: F401
from tests.test_v11_toolagent import env  # noqa: F401


def _prices(entries):
    from strata.api.settings import set_setting
    set_setting("llm.prices", entries)


def _try(calls):
    m = L.OpenAICompat("openai", "https://api.openai.com/v1", "sk-test-not-a-real-key", "gpt-4.1-mini")
    out = {}
    try:
        s = L.spent_usd()
        out["spent"] = {k: s.get(k) for k in ("usd", "limit", "error") if k in s}
    except Exception as e:  # noqa: BLE001
        out["spent"] = "raised " + type(e).__name__
    try:
        L.spend_guard(m)
        out["guard"] = "LET THROUGH"
    except L.LLMError as e:
        out["guard"] = "refused"
    n = len(calls)
    try:
        m.text("s", [{"role": "user", "content": "hi"}])
        out["call"] = "SENT to the (recorded) transport" if len(calls) > n else "returned without sending"
    except L.LLMError:
        out["call"] = "refused, nothing sent" if len(calls) == n else "refused after sending"
    return out


def test_probe_price(env, transport):
    _set(5)
    record("anthropic", OPUS, 2_000_000, 0)  # US$8 at the listed price, above the limit of US$5
    print("\nPROBE limit 5, used 8, no custom price:", _try(transport))
    for bad in ([NAN, NAN], ["nan", "nan"], [-100, -100]):
        _prices({f"anthropic:{OPUS}": bad})
        print(f"PROBE limit 5, used 8, stored price {bad!r}:", _try(transport))


def test_probe_limit(env, transport):
    record("anthropic", OPUS, 2_000_000, 0)
    for limit in ("inf", INF, "1e999", "nan"):
        try:
            _set(limit)
        except Exception as e:  # noqa: BLE001
            print(f"\nPROBE stored limit {limit!r}: could not be stored ({type(e).__name__})")
            continue
        shown = None
        try:
            shown = L.status()["spend"].get("limit")
        except Exception as e:  # noqa: BLE001
            shown = "status raised " + type(e).__name__
        print(f"\nPROBE stored limit {limit!r}: Settings is given limit={shown!r};", _try(transport))


def test_probe_table(env, transport):
    # the user stored US$100 per million input tokens for the model, in a table that can or cannot be read
    _set(5)
    record("anthropic", OPUS, 1_000_000, 0)  # US$4 at the listed price (under the limit), US$100 at the stored one (over it)
    print("\nPROBE limit 5, 1M input tokens used, no stored table:", _try(transport))
    for table in ('{"anthropic:%s": [100, 500]}' % OPUS, '{"anthropic:%s": [100, 500],}' % OPUS, [100, 500], "not a table"):
        _prices(table)
        print(f"PROBE limit 5, 1M input tokens used, stored table {table!r}:", _try(transport))


def _locked(*a, **k):
    import sqlite3
    raise sqlite3.OperationalError("database is locked")


def test_probe_record(env, transport, monkeypatch):
    # US$8 is recorded against a limit of US$5; then the record of use cannot be read (the database is locked)
    from strata.api import db
    _set(5)
    record("anthropic", OPUS, 2_000_000, 0)
    print("\nPROBE limit 5, used 8, the record of use readable:", _try(transport))
    monkeypatch.setattr(db, "usage_summary", _locked)
    print("PROBE limit 5, used 8, the record of use locked:", _try(transport))
