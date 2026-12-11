"""Each statistic of the lab against a known value: a hand calculation, scipy, or a property that holds by construction.
All inputs are synthetic draws."""
from __future__ import annotations

import math

import numpy as np
import pytest
from scipy import stats as sps

from strata.lab import stats as LS


def test_bootstrap_interval_of_iid_draws_matches_the_normal_interval():
    rng = np.random.default_rng(1)
    x = rng.normal(1.0, 10.0, 2000)
    b = LS.bootstrap_mean(x, draws=4000, mean_block=5)
    assert b["mean"] == pytest.approx(x.mean())
    half = 1.959964 * x.std(ddof=1) / math.sqrt(x.size)
    assert (b["ci"][1] - b["ci"][0]) / 2 == pytest.approx(half, rel=0.12)
    # one-sided p against the t-test's
    t_p = sps.ttest_1samp(x, 0.0, alternative="greater").pvalue
    assert b["p_one_sided"] == pytest.approx(t_p, abs=0.03)


def test_bootstrap_ignores_sessions_without_a_trade_but_keeps_them_in_the_blocks():
    x = np.array([np.nan, 2.0, np.nan, 4.0, 6.0, np.nan] * 50)
    b = LS.bootstrap_mean(x, draws=500)
    assert b["mean"] == pytest.approx(4.0) and b["trades"] == 150


def test_bootstrap_interval_widens_when_returns_are_clustered_in_time():
    rng = np.random.default_rng(2)
    shocks = np.repeat(rng.normal(0, 1, 200), 10)  # ten consecutive sessions share one shock
    iid = LS.bootstrap_mean(shocks, draws=2000, mean_block=1)
    blk = LS.bootstrap_mean(shocks, draws=2000, mean_block=10)
    assert (blk["ci"][1] - blk["ci"][0]) > 1.8 * (iid["ci"][1] - iid["ci"][0])


def test_benjamini_hochberg_against_a_hand_calculation():
    # sorted 0.005, 0.01, 0.03, 0.04 (m=4): 0.02, 0.02, 0.04, 0.04 after the step-up minimum
    assert LS.benjamini_hochberg([0.01, 0.04, 0.03, 0.005]) == pytest.approx([0.02, 0.04, 0.04, 0.02])
    assert LS.benjamini_hochberg([0.5, None]) == [0.5, None]


def test_deflated_sharpe_with_one_trial_is_the_probabilistic_sharpe_by_hand():
    rng = np.random.default_rng(3)
    r = rng.normal(0.001, 0.01, 750)
    sr = r.mean() / r.std(ddof=1)
    z = (r - r.mean()) / r.std()
    skew, kurt = (z ** 3).mean(), (z ** 4).mean()
    psr = sps.norm.cdf(sr * math.sqrt(r.size - 1) / math.sqrt(1 - skew * sr + (kurt - 1) / 4 * sr * sr))
    out = LS.deflated(r, 1, [sr])
    assert out["dsr"] == pytest.approx(psr, rel=1e-9) and out["psr"] == pytest.approx(psr, rel=1e-9)
    # with many trials of dispersed Sharpe ratios the bar rises and the DSR falls
    assert LS.deflated(r, 1000, rng.normal(0, 0.03, 1000))["dsr"] < psr


def test_reality_check_with_one_strategy_matches_the_one_sided_t_test():
    rng = np.random.default_rng(4)
    x = rng.normal(0.08, 1.0, 500)
    out = LS.reality_check(x, draws=4000, mean_block=1)
    assert out["rc_p"] == pytest.approx(sps.ttest_1samp(x, 0.0, alternative="greater").pvalue, abs=0.03)


def test_reality_check_and_spa_hold_their_level_under_the_null():
    rng = np.random.default_rng(5)
    rc, spa = [], []
    for _ in range(120):
        M = rng.normal(0, 1, (250, 6))
        o = LS.reality_check(M, draws=300, mean_block=1, seed=int(rng.integers(1e9)))
        rc.append(o["rc_p"] < 0.05)
        spa.append(o["spa_p"] < 0.05)
    assert np.mean(rc) <= 0.12 and np.mean(spa) <= 0.12


def test_spa_is_not_diluted_by_poor_strategies_the_way_the_reality_check_is():
    rng = np.random.default_rng(6)
    good = rng.normal(0.15, 1.0, (400, 1))
    bad = rng.normal(-0.5, 3.0, (400, 40))  # noisy, clearly losing strategies
    o = LS.reality_check(np.hstack([good, bad]), draws=2000, mean_block=1)
    assert o["best"] == 0 and o["spa_p"] <= o["rc_p"] and o["spa_p"] < 0.05


def test_top_days_removed_and_by_year_by_hand():
    x = np.array([10.0, -1, 2, 3, np.nan, 50, 40, 30, 20, 1])
    assert LS.top_days_removed(x, 5) == pytest.approx(np.mean([-1, 1, 2, 3]))
    t = LS.by_year([1.0, np.nan, -3.0, 2.0], ["2020-12-30", "2020-12-31", "2021-01-04", "2021-01-05"])
    assert t == {"2020": {"trades": 1, "mean_bp": 1.0, "positive": True}, "2021": {"trades": 2, "mean_bp": -0.5, "positive": False}}


def test_placebo_mean_is_the_average_over_sessions_and_a_real_edge_beats_it():
    S = 200
    px = np.full((S, 391), 100.0)
    px[:20, 90:] = 101.0  # twenty sessions rise 1% between minute 30 and minute 90
    n = 20
    pi = {"px": px, "entry": np.full(n, 30), "exit": np.full(n, 90), "dir": np.ones(n, int), "cost_bp": 0.0, "actual": 100.0}
    out = LS.placebo(pi, draws=2000)
    assert out["placebo_mean_bp"] == pytest.approx(100.0 * 20 / S, rel=0.1)
    assert out["p"] < 0.01
    pi["actual"] = 10.0  # what a random entry earns on average: not distinguishable
    assert LS.placebo(pi, draws=2000)["p"] > 0.3


def test_expected_maximum_sharpe_and_deflated_sharpe_reproduce_the_published_example():
    """Bailey and Lopez de Prado (2014), 'The Deflated Sharpe Ratio', numerical example: 100 trials whose Sharpe ratios have
    variance 0.5 annualised (0.5/250 per day), a selected Sharpe ratio of 2.5 annualised over 1,250 days, skewness -3 and
    kurtosis 10: expected maximum 0.1132 per day and DSR 0.9004. The lab's deflated() is then checked on returns against
    the same formula written out by hand."""
    from strata.optimize.overfitting import expected_max_sharpe
    sr0 = expected_max_sharpe(100, 0.5 / 250)
    assert sr0 == pytest.approx(0.1132, abs=5e-5)
    sr = 2.5 / math.sqrt(250)
    assert sps.norm.cdf((sr - sr0) * math.sqrt(1249) / math.sqrt(1 + 3 * sr + 9 / 4 * sr * sr)) == pytest.approx(0.9004, abs=5e-5)
    rng = np.random.default_rng(4)
    r = rng.standard_t(5, 1250) * 0.01 + 0.0006
    trials = rng.normal(0, 0.03, 300)
    srh, sk, ku = r.mean() / r.std(ddof=1), sps.skew(r), sps.kurtosis(r, fisher=False)
    g = 0.5772156649
    emax = trials.std(ddof=1) * ((1 - g) * sps.norm.ppf(1 - 1 / 300) + g * sps.norm.ppf(1 - 1 / (300 * math.e)))
    hand = sps.norm.cdf((srh - emax) * math.sqrt(1249) / math.sqrt(1 - sk * srh + (ku - 1) / 4 * srh ** 2))
    assert LS.deflated(r, 300, trials)["dsr"] == pytest.approx(hand, abs=1e-9)
