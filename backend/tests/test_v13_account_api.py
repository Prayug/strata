"""V13: the /api/account routes (the /account page). The trades here are SYNTHETIC (made up below, labelled so), never market data.

The routes call strata.account.tools, so each figure is checked against that tool called directly on the same trades."""
from __future__ import annotations

from datetime import date, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from strata.account import tools as AT
from strata.api import account_api as A
from strata.plan.toolkit import ToolError


def synthetic_stored_trades(n: int = 120, seed: int = 3) -> list[dict]:
    """SYNTHETIC stored-backtest trades: one a weekday, a repeating win/loss pattern with mae/mfe."""
    out, d, k = [], date(2024, 1, 2), 0
    pattern = [400, -250, 300, -350, 500, -200, -300, 250]
    while len(out) < n:
        if d.weekday() < 5:
            pnl = pattern[(k + seed) % len(pattern)]
            out.append({"id": k + 1, "entry_time": f"{d.isoformat()}T10:00:00", "exit_time": f"{d.isoformat()}T15:00:00", "pnl": pnl,
                        "commissions": 2.0, "slippage": 1.0, "legs": [{"kind": "option", "contracts": 1}],
                        "mfe": max(pnl, 0) + 50, "mae": min(pnl, 0) - 60})
            k += 1
        d += timedelta(days=1)
    return out


class FakeResults:
    def __init__(self, recs: dict):
        self.recs = recs

    def load(self, rid: str) -> dict:
        if rid not in self.recs:
            raise ToolError("not_found", f"No result {rid!r} is stored.")
        return self.recs[rid]


class FakeToolkit:
    """Stands in for the toolkit's reading of stored results; the account functions themselves are the real ones."""
    def __init__(self):
        self.results = FakeResults({
            "synthetic001": {"kind": "backtest", "status": "confirmed", "question": "SYNTHETIC test backtest", "plan": {"symbol": "SPY"}, "_trades": synthetic_stored_trades()},
            "withheld0001": {"kind": "backtest", "status": "withheld", "_trades": synthetic_stored_trades()},
            "study0000001": {"kind": "study", "status": "confirmed"},
        })

    def _trades(self, rid: str):
        rec = self.results.load(rid)
        if rec.get("kind") != "backtest":
            raise ToolError("invalid_arguments", "This is a study result: the sessions behind it are listed by get_rows.")
        return rec.get("_trades") or [], rec


RULES = {"starting_balance": 50000, "profit_target": 1500, "drawdown": {"kind": "trailing_end_of_day", "amount": 1000}}


@pytest.fixture()
def client(tmp_path, monkeypatch):
    tk = FakeToolkit()
    monkeypatch.setattr(A, "_toolkit", lambda: tk)
    monkeypatch.setattr(A, "_store", lambda: tmp_path / "account" / "rule_sets.json")
    app = FastAPI()
    app.include_router(A.router)
    c = TestClient(app)
    c.tk = tk  # type: ignore[attr-defined]
    return c


def test_pass_rate_route_gives_the_same_figures_as_the_assistants_tool(client):
    r = client.post("/api/account/pass-rate", json={"result_id": "synthetic001", "rules": RULES})
    assert r.status_code == 200, r.text
    got = r.json()
    direct = AT.account_pass_rate(client.tk, rules=RULES, result_id="synthetic001")
    for k in ("starts", "decided_starts", "conservative", "optimistic", "failed_by_rule", "interval_95", "trading_days_to_pass"):
        assert got[k] == direct[k], k
    assert got["starts"] == 120 and len(got["starts_by_day"]) == 120
    assert "not independent" in got["interval_is"]


def test_starts_by_day_agree_with_the_pass_rate_counts(client):
    got = client.post("/api/account/pass-rate", json={"result_id": "synthetic001", "rules": RULES}).json()
    main = got["conservative"] or got["optimistic"]
    counts = {s: sum(x["status"] == s for x in got["starts_by_day"]) for s in ("passed", "failed", "unresolved")}
    assert (counts["passed"], counts["failed"], counts["unresolved"]) == (main["passed"], main["failed"], main["unresolved_censored"])


def test_example_accounts_are_followed_day_by_day_from_their_start(client):
    got = client.post("/api/account/pass-rate", json={"result_id": "synthetic001", "rules": RULES}).json()
    assert got["example_accounts"], "the synthetic path has passes and failures, so examples exist"
    for ex in got["example_accounts"]:
        assert ex["daily"][0]["day"] == ex["start_day"]
        one = AT.account_simulate(client.tk, rules=RULES, result_id="synthetic001", start_day=ex["start_day"])
        assert one["daily"] == ex["daily"] and one["status"] == ex["status"]


def test_invalid_rules_are_refused_in_the_rules_modules_words(client):
    bad = {**RULES, "consistency": {"max_day_percent": 50}, "profit_target": None}
    r = client.post("/api/account/pass-rate", json={"result_id": "synthetic001", "rules": bad})
    assert r.status_code == 422
    assert "consistency rule is a condition of passing" in r.json()["detail"]
    r = client.post("/api/account/check", json={"rules": {"starting_balance": 50000, "drawdown": {"kind": "weekly", "amount": 10}}})
    assert r.status_code == 422 and "drawdown kind" in r.json()["detail"]


def test_a_rule_the_module_does_not_know_is_refused_not_dropped(client):
    r = client.post("/api/account/check", json={"rules": {**RULES, "flat_by": "15:55"}})
    assert r.status_code == 422 and "flat by: not a rule Strata can simulate" in r.json()["detail"]


def test_withheld_study_and_missing_results_are_refused(client):
    r = client.post("/api/account/pass-rate", json={"result_id": "withheld0001", "rules": RULES})
    assert r.status_code == 422 and "withheld" in r.json()["detail"]
    r = client.post("/api/account/pass-rate", json={"result_id": "study0000001", "rules": RULES})
    assert r.status_code == 422 and "study" in r.json()["detail"]
    r = client.post("/api/account/pass-rate", json={"result_id": "nosuchresult", "rules": RULES})
    assert r.status_code == 404


def test_check_reads_the_rules_back_in_plain_english(client):
    r = client.post("/api/account/check", json={"rules": RULES})
    assert r.status_code == 200 and r.json()["reading"].startswith("An account that starts with $50,000.")


def test_rule_sets_are_saved_listed_and_deleted_under_the_users_names(client, tmp_path):
    assert client.get("/api/account/rule-sets").json()["saved"] == []
    r = client.put("/api/account/rule-sets/My evaluation", json={"rules": RULES})
    assert r.status_code == 200
    listed = client.get("/api/account/rule-sets").json()
    assert [s["name"] for s in listed["saved"]] == ["My evaluation"] and listed["saved"][0]["rules"]["profit_target"] == 1500
    assert (tmp_path / "account" / "rule_sets.json").is_file()
    assert all(e["example"] and e["name"].startswith("Example:") for e in listed["examples"])
    assert client.delete("/api/account/rule-sets/My evaluation").status_code == 200
    assert client.get("/api/account/rule-sets").json()["saved"] == []
    assert client.delete("/api/account/rule-sets/My evaluation").status_code == 404


def test_saving_invalid_rules_or_an_example_name_is_refused(client):
    assert client.put("/api/account/rule-sets/x", json={"rules": {"starting_balance": -5}}).status_code == 422
    r = client.put("/api/account/rule-sets/Example: mine", json={"rules": RULES})
    assert r.status_code == 422 and "Example:" in r.json()["detail"]


def test_examples_are_valid_rules_and_name_no_firm():
    from strata.account.rules import parse_rules
    for e in A.EXAMPLES:
        parse_rules(e["rules"])
        assert "not any firm" in e["rules"]["source"]


def test_monte_carlo_route_matches_the_tool_and_refuses_the_parametric_method(client):
    body = {"result_id": "synthetic001", "rules": RULES, "n_sims": 300, "horizon_days": 120}
    got = client.post("/api/account/monte-carlo", json=body).json()
    direct = AT.account_monte_carlo(client.tk, rules=RULES, result_id="synthetic001", n_sims=300, horizon_days=120)
    assert got["conservative"] == direct["conservative"] and got["assumptions"] == direct["assumptions"]
    r = client.post("/api/account/monte-carlo", json={**body, "method": "parametric"})
    assert r.status_code == 422
    r = client.post("/api/account/monte-carlo", json={**body, "n_sims": 10_000_000})
    assert r.status_code == 422 and "simulated accounts: a whole number from 100 to 20,000" in r.json()["detail"]


def test_iid_monte_carlo_on_dependent_trades_comes_back_not_run_with_its_reason(client):
    # SYNTHETIC: a strongly repeating pattern is serially dependent, so the IID method must refuse unless asked to go ahead
    got = client.post("/api/account/monte-carlo", json={"result_id": "synthetic001", "rules": RULES, "method": "iid_trades", "n_sims": 200, "horizon_days": 100}).json()
    if got["dependence"].get("material") is not False:
        assert got["status"] == "not_run" and "not appropriate" in got["iid_warning"]
    else:
        assert got["status"] == "ok"
