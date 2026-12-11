"""V13 fix 6: an official close is snapped to the cent only when it is a cent price stored as float32.

V13 fix 2 rounded every official close to the cent, so that 218.00999450683594 (218.01 stored as float32) settles a $0.01
option. It also moved closes that really have fractions of a cent (an adjusted or a synthetic series) by up to half a cent, and
the study engine then disagreed with the session features that read the same closes unrounded (tests/test_v4_research.py, which
passed at e526ec0). The engine and the audit apply the same rule, each with its own code. All values here are synthetic.
"""
from __future__ import annotations

from datetime import date

import numpy as np
import polars as pl

from strata.engine.market import cent_close


def test_a_cent_price_stored_as_float32_is_the_cent_it_stands_for():
    for cents in (218.01, 548.62, 0.07, 1234.56, 35.1):
        stored = float(np.float32(cents))  # float32 holds most of them only approximately (218.00999450683594)
        assert cent_close(stored) == cents
    assert list(cent_close(np.array([float(np.float32(218.01)), float(np.float32(99.99))]))) == [218.01, 99.99]


def test_a_close_with_real_fractions_of_a_cent_is_kept_as_it_is():
    for v in (100.123, 1.92168, 487.3349, 59.995):
        assert cent_close(v) == v
    out = cent_close(np.array([100.123, np.nan, float(np.float32(218.01))]))
    assert out[0] == 100.123 and np.isnan(out[1]) and out[2] == 218.01


def test_the_audit_snaps_the_same_closes_and_keeps_the_same_others():
    from strata.plan.audit import _Data

    class Store:
        def official_closes(self, sym):
            return pl.DataFrame({"date": [date(2025, 7, 1), date(2025, 7, 2)], "close": [float(np.float32(218.01)), 100.123]})

    d = _Data.__new__(_Data)
    d._daily, d.store, d.sym = None, Store(), "IWM"
    assert d.official_close(date(2025, 7, 1)) == 218.01 == cent_close(float(np.float32(218.01)))
    assert d.official_close(date(2025, 7, 2)) == 100.123 == cent_close(100.123)
