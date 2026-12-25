"""The registered rules of the desk crypto-direction, written down before any result. One dict is one exact rule."""
TEAM = "crypto-direction"

T0 = {"coin": "BTC", "signal": "ma", "days": [5, 10, 20, 50, 100], "vol_target": 0.40, "vol_days": 30, "cap": 1.0, "short": False, "band": 0.0, "every": "day", "delay_h": 1, "early": "close", "cost_bp": 10}
TREND = [T0, {**T0, "coin": "ETH"}, {**T0, "coin": "BTC+ETH"}, {**T0, "vol_target": None}, {**T0, "days": [5, 10, 20]}, {**T0, "days": [20, 50, 100]}, {**T0, "band": 0.2}, {**T0, "every": "Monday"},
         {**T0, "short": True}, {**T0, "signal": "past_return", "days": [7, 14, 21, 28]}]

C0 = {"coin": "BTC", "hold": "cme_shut", "side": 1, "from": "2017-12-22", "cost_bp": 10}
CLOCK = [C0, {**C0, "coin": "ETH"}, {**C0, "hold": "monday_open"}, {**C0, "hold": "nyse_session", "from": "2016-01-04"}, {**C0, "hold": "outside_nyse_session", "from": "2016-01-04"},
         {**C0, "hold": "last_two_utc_hours", "from": "2016-01-04"}, {**C0, "hold": "month_turn", "from": "2011-08-19"}, {**C0, "hold": "quarter_turn", "from": "2011-08-19"}]

W0 = {"coin": "BTC", "window": "weekend", "thr_sd": 1.0, "sd_events": 52, "min_events": 26, "exit_h": 25, "thin_only": False, "cost_bp": 10}
WEEKEND = [W0, {**W0, "coin": "ETH"}, {**W0, "coin": "BTC+ETH"}, {**W0, "thr_sd": 0.5}, {**W0, "thr_sd": 1.5}, {**W0, "thin_only": True}, {**W0, "exit_h": 22}, {**W0, "exit_h": 49}, {**W0, "window": "midweek"}]

R0 = {"pair": "ETH/BTC", "signal": "beta_adjusted", "days": [7, 14, 21, 28], "beta_days": 60, "neutral": "beta", "vol_target": None, "every": "day", "cost_bp": 10}
RELMOM = [R0, {**R0, "signal": "ratio"}, {**R0, "days": [7]}, {**R0, "days": [14]}, {**R0, "days": [28]}, {**R0, "every": "Monday"}, {**R0, "signal": "ratio", "neutral": "dollar"}, {**R0, "vol_target": 0.20}]
