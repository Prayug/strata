"""A signal that keeps its settings in a dataclass, developed in one process and validated in the next, as the application does. SYNTHETIC."""
from lib import *
import dataclasses
n = int(np.busday_count("2016-01-04", "2025-01-02")); g = np.random.default_rng(4)
ret = g.normal(0, 4e-4, (n, M)); ret[:, 31:330] += np.sign(ret[:, :30].sum(axis=1))[:, None] * 12e-4 / 299
m = D.from_arrays(days(n, "2016-01-04"), {"SPY": bars_from(ret, g.normal(0, .004, n), 4)}, vix_prev=15 + 5 * g.random(n), label="SYNTHETIC process")
@dataclasses.dataclass(frozen=True)
class Config:
    at: int = 30
    last: int = 29
CFG = Config()
@St.register_signal("half_hour_cfg")
def f(d, sym, p):
    """follow the first half hour"""
    b = d.symbols[sym]
    return np.full(len(d), CFG.at), np.where(b.close[:, CFG.last] > b.open[:, 0], 1, -1)
RULE = {"symbol": "SPY", "entry": {"type": "custom", "name": "half_hour_cfg"}, "exit": {"at": "15:00"}}
if sys.argv[1] == "develop":
    r = reg("a9")
    for i in (1, 2):
        try:
            row = St.evaluate(RULE, m, registry=r, team="T", family="f", full=False); print(f"development, call {i}: ok, mean {row['metrics']['mean_bp']:.1f} bp, sha {row['signal_sha']}")
        except P.ProtocolError as err: print(f"development, call {i}: REFUSED: {str(err)[:190]}")
    r.register_candidate("f", St.normalise(RULE), "T")
else:
    r = Registry(f"{HERE}/reg/a9")
    try:
        row = St.evaluate(RULE, m, "validation", registry=r, team="T", family="f"); print(f"validation in a new process: ok, mean {row['metrics']['mean_bp']:.1f} bp")
    except P.ProtocolError as err: print("validation in a new process: REFUSED:", str(err)[:260])
