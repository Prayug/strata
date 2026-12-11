"""The legacy Research Lab study's VIX regime (strata.research.study.vix_prev_session): the VIX close dated the instrument's
previous session, not the VIX file's previous row (the VIX has rows on market holidays). Hand-made day numbers and closes."""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from strata.research.study import vix_prev_session

# day numbers: 25 = Wednesday, 26 = Thanksgiving (VIX row only), 27 = Friday
SPY = SimpleNamespace(days=np.array([24, 25, 27]))
VIX = SimpleNamespace(days=np.array([24, 25, 26, 27]), d_c=np.array([20.0, 28.29, 26.80, 23.81]))


def test_the_session_after_a_holiday_takes_the_vix_of_the_instruments_previous_session():
    assert vix_prev_session(VIX, SPY, 2) == 28.29      # not 26.80, the Thanksgiving row


def test_no_vix_row_on_the_previous_session_gives_no_value():
    assert vix_prev_session(SimpleNamespace(days=np.array([24, 26, 27]), d_c=np.array([20.0, 26.8, 23.81])), SPY, 2) is None
    assert vix_prev_session(VIX, SPY, 0) is None and vix_prev_session(None, SPY, 2) is None
