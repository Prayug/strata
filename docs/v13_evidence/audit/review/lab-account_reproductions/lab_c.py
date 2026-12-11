"""Does normalise() refuse a spec whose decision or stop would read bars after the fill?"""
from strata.lab.strategy import normalise, known_at
def t(name, spec):
    try:
        s = normalise(spec); print(" ACCEPTED:", name, "->", {k: s[k] for k in ("entry", "exit")}, "filters", s.get("filters"), "signal_minutes", s.get("signal_minutes"))
    except Exception as e:
        print(" refused :", name, "->", str(e)[:160])
B = {"symbol": "SPY", "direction": "long", "exit": {"at": "15:00"}}
t("time 09:45, direction follow first_n(30)", {**B, "entry": {"type": "time", "at": "09:45"}, "direction": "follow", "signal": "first_n", "signal_minutes": 30})
t("time 10:00, direction follow first_n(30)", {**B, "entry": {"type": "time", "at": "10:00"}, "direction": "follow", "signal": "first_n", "signal_minutes": 30})
t("time 09:59, follow first_n(30)", {**B, "entry": {"type": "time", "at": "09:59"}, "direction": "follow", "signal": "first_n", "signal_minutes": 30})
t("time 09:45, follow rel_strength(30) vs QQQ", {**B, "entry": {"type": "time", "at": "09:45"}, "direction": "follow", "signal": "rel_strength", "signal_minutes": 30, "other": "QQQ"})
t("time 09:45, filter first_n_bp(30)", {**B, "entry": {"type": "time", "at": "09:45"}, "filters": [{"feature": "first_n_bp", "minutes": 30, "min": 0}]})
t("time 09:45, filter or_width_bp(30)", {**B, "entry": {"type": "time", "at": "09:45"}, "filters": [{"feature": "or_width_bp", "minutes": 30, "min": 0}]})
t("time 09:45, stop = 1 x opening range(30)", {**B, "entry": {"type": "time", "at": "09:45"}, "exit": {"at": "15:00", "stop": {"kind": "or", "value": 1.0, "minutes": 30}}})
t("time 09:45, stop or_edge(30)", {**B, "entry": {"type": "time", "at": "09:45"}, "exit": {"at": "15:00", "stop": {"kind": "or_edge", "minutes": 30}}})
t("time 09:45, target = 2 x opening range(60)", {**B, "entry": {"type": "time", "at": "09:45"}, "exit": {"at": "15:00", "target": {"kind": "or", "value": 2.0, "minutes": 60}}})
t("vwap_dev from 09:31 with filter first_n_bp(60)", {**B, "entry": {"type": "vwap_dev", "bp": 20, "from": "09:31"}, "direction": "fade", "filters": [{"feature": "first_n_bp", "minutes": 60, "min": 0}]})
t("time 09:30 (fill on the first bar's open) with gap filter", {**B, "entry": {"type": "time", "at": "09:30"}, "filters": [{"feature": "gap_bp", "max": -20}]})
