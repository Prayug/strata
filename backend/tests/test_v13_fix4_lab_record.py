"""V13 fix4, the lab's page on the real research record (all fixtures here are SYNTHETIC registries written by the test).

- the neighbourhood rule and the neighbourhood map read a research team's custom signal from its recorded rows, without the
  signal's function registered in this process (the final officer's "corrected stability is None" for the QQQ noise band, and
  the empty map frame of 130 findings, both came from `normalise` refusing an unregistered custom signal);
- the summary counts hypothesis families, not the families of a superseded copy of a team's registry or a one-evaluation check;
- a market-neutral pair finding says its figures are one leg's and carries the pair's own figures from the record;
- a finding without a map says why; list titles are cut at a word boundary.
"""
from __future__ import annotations

import json

import numpy as np
import pytest

from strata.api import lab_api as A
from strata.lab import investigate as I
from strata.lab.registry import Registry, spec_hash
from strata.lab.robust import stability
from strata.lab.strategy import CUSTOM, SpecError, normalise

SIG = "team_signal_not_registered_here"


def _spec(p: int, q: int) -> dict:
    return {"symbol": "QQQ", "direction": "long", "entry": {"type": "custom", "name": SIG, "params": {"p": p, "q": q}}, "exit": {"at": "eod"}}


def _row(spec: dict, family: str, mean: float, source: str = "T1") -> dict:
    s = normalise(spec, require_registered=False)
    return {"family": family, "team": source, "team_registry": source, "split": "development", "status": "ok", "kind": "grid", "asset": "shares",
            "spec": s, "spec_hash": spec_hash(s), "metrics": {"mean_bp": mean, "trades": 120}}


@pytest.fixture()
def custom_lab(tmp_path):
    assert SIG not in CUSTOM
    lab = I.Lab(tmp_path / "lab")
    reg = lab.registry
    grid = [(p, q) for p in (1, 2, 3) for q in (10, 20)]
    rows = reg.record([_row(_spec(p, q), "fam-custom", 2.0 + p + q / 10) for p, q in grid], np.zeros((len(grid), 2, 5)))  # SYNTHETIC figures
    reg.record_grid("fam-custom", "T1", "development", _spec(2, 10), {"entry.params.p": [1, 2, 3], "entry.params.q": [10, 20]}, [r["id"] for r in rows])
    return lab


def test_an_unregistered_custom_signal_is_refused_for_evaluation_but_laid_out_for_reading():
    with pytest.raises(SpecError):
        normalise(_spec(1, 10))
    s = normalise(_spec(1, 10), require_registered=False)
    assert s["entry"]["params"] == {"p": 1, "q": 10}


def test_the_neighbourhood_rule_reads_a_custom_signals_recorded_rows_without_its_function(custom_lab):
    st = stability(custom_lab.registry, "fam-custom", _spec(2, 10))
    assert st["stable"] is True and st["neighbours"] == 3 and st["share_positive"] == 1.0


def test_a_custom_signal_finding_gets_its_neighbourhood_map_and_the_rule_applied_by_the_server(custom_lab):
    rules = normalise(_spec(2, 10), require_registered=False)
    record = {"family": "fam-custom", "rules": rules, "configurations_tested_family": 6}
    hm = A._safe_heatmap(custom_lab, record)
    assert hm is not None and hm["marked"] == {"x": 2, "y": 10}
    assert hm["z"][0][1] == pytest.approx(5.0)  # q = 10 row, p = 2 column: 2 + 2 + 1
    dev = next(r for r in custom_lab.registry.rows() if r["spec_hash"] == spec_hash(rules))
    assert A._stability_now(custom_lab, record, dev)["stable"] is True


def _write_finding(lab: I.Lab, fid: str, family: str, reasons: list[str] | None = None, **extra) -> None:
    folder = lab.root / "findings"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{fid}.json").write_text(json.dumps({"id": fid, "family": family, "hypothesis": "SYNTHETIC", "classification": "Rejected",
                                                   "classification_reasons": reasons or ["SYNTHETIC"], **extra}))


def test_the_summary_counts_hypothesis_families_not_superseded_copies_or_harness_checks(custom_lab):
    reg = custom_lab.registry
    reg.record([_row(_spec(1, 10), "T2/fam-b", 1.0, "T2"), _row(_spec(1, 10), "OLD_SUPERSEDED/fam-b", 1.0, "registry_old_SUPERSEDED"),
                _row(_spec(9, 9), "smoke", 0.0, "T2")], np.zeros((3, 2, 5)))
    _write_finding(custom_lab, "f1", "fam-custom")
    _write_finding(custom_lab, "f2", "T2/fam-b")
    s = A.summary(custom_lab)
    assert s["families"] == 2 and s["families_recorded"] == 4
    assert {(f["family"], f["reason"]) for f in s["families_not_counted"]} == {("OLD_SUPERSEDED/fam-b", "superseded"), ("smoke", "no_finding")}
    assert s["configurations"] == reg.trials()  # every configuration tried still counts against the search


PAIR = "OFFICER JUDGMENT: Market-neutral pair (two registered legs, one strategy): SYNTHETIC"


def test_a_market_neutral_pair_finding_says_its_figures_are_one_leg_and_carries_the_pairs_own():
    rec = {"classification_reasons": [PAIR, "leg"], "sensitivity": {"pair": "QQQ-SPY", "leg_ids": ["e1", "e2"], "pair_development": {"trades": 279, "mean_bp": 2.484, "ci": [0.4, 4.48], "p": 0.0081},
                                                                   "pair_2x_mean_bp": 1.48, "pair_4x_mean_bp": -0.52, "pair_placebo": {"p": 0.001, "placebo_mean_bp": -0.98}}}
    p = A._pair(rec)
    assert p["one_leg"] and p["development"]["mean_bp"] == 2.484 and p["mean_bp_4x"] == -0.52 and p["placebo"]["p"] == 0.001
    assert A._pair({"classification_reasons": ["not significant", PAIR]}) is None  # only when the first reason says so


def test_the_findings_list_marks_a_pair_row_as_one_leg(monkeypatch, custom_lab):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from strata.lab import tools as T
    _write_finding(custom_lab, "fp", "fam-custom", [PAIR], sensitivity={"pair_development": {"trades": 10, "mean_bp": 1.5}})
    monkeypatch.setattr(T, "findings_list", lambda lab, cls=None, search=None, limit=200: {"findings": [{"id": "fp", "title": "x"}], "total": 1, "trials_program": 6})
    monkeypatch.setattr(A, "_lab", lambda: custom_lab)
    app = FastAPI()
    app.include_router(A.router)
    row = TestClient(app).get("/api/lab/findings").json()["findings"][0]
    assert row["one_leg"] is True and row["pair_dev_mean_bp"] == 1.5 and row["pair_dev_trades"] == 10


def test_a_finding_without_a_map_says_why(custom_lab):
    assert A._no_map(custom_lab, {"rules": {"kind": "options_plan"}}) == "options"
    assert A._no_map(custom_lab, {"rules": _spec(1, 10), "configurations_tested_family": 1}) == "single_configuration"
    assert A._no_map(custom_lab, {"family": "fam-custom", "rules": normalise(_spec(7, 70), require_registered=False), "configurations_tested_family": 6}) == "custom_not_in_grid"


def test_list_titles_are_cut_at_a_word_boundary_with_an_ellipsis():
    long = "when one ETF's first-n-minute volume exceeds the other's by a factor and it also leads on relative strength " * 3
    t = A.short_title(long)
    assert len(t) <= 201 and t.endswith("…") and long.startswith(t[:-1]) and long[len(t) - 1] == " "
    assert A.short_title("short title") == "short title"


def test_an_unknown_finding_is_a_404_in_plain_words_without_a_tool_name(monkeypatch, custom_lab):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    monkeypatch.setattr(A, "_lab", lambda: custom_lab)
    app = FastAPI()
    app.include_router(A.router)
    r = TestClient(app).get("/api/lab/findings/not-a-real")
    assert r.status_code == 404 and r.json()["detail"] == "There is no finding 'not-a-real' in the lab's record."


def test_a_merged_record_without_calendars_shows_the_splits_bounds_as_its_period_and_says_so(custom_lab):
    row = custom_lab.registry.rows(split="development")[0]
    s = A._split_figures(custom_lab, row)
    assert (s["first"], s["last"], s["period_basis"]) == ("2016-01-04", "2021-12-31", "protocol_split")
