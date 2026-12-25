"""Why an honest rule that holds a small class of its own 'changed something it carries while it was asked'. SYNTHETIC."""
from lib import *
import dataclasses, enum
S = 400
g = np.random.default_rng(5)
m = D.from_arrays(days(S, "2016-01-04"), {"SPY": bars_from(g.normal(0, 4e-4, (S, M)), g.normal(0, .004, S), 5)}, vix_prev=15 + 5 * g.random(S), label="SYNTHETIC noise 5")
@dataclasses.dataclass(frozen=True)
class Config:
    at: int = 30
    until: int = 29
CFG = Config()
class Side(enum.IntEnum):
    LONG = 1
    SHORT = -1
class Plain:
    AT = 30
    UNTIL = 29
class Ma:
    def __init__(self, n): self.n = n
    def __call__(self, d, sym, p):
        b = d.symbols[sym]
        return np.full(len(d), 30), np.where(b.close[:, self.n] > b.open[:, 0], 1, -1)
class Helper:
    def side(self, b): return np.where(b.close[:, 29] > b.open[:, 0], 1, -1)
H = Helper()
def by_config(d, sym, p):
    b = d.symbols[sym]
    return np.full(len(d), CFG.at), np.where(b.close[:, CFG.until] > b.open[:, 0], 1, -1)
def by_enum(d, sym, p):
    b = d.symbols[sym]
    return np.full(len(d), 30), np.where(b.close[:, 29] > b.open[:, 0], int(Side.LONG), int(Side.SHORT))
def by_plain(d, sym, p):
    b = d.symbols[sym]
    return np.full(len(d), Plain.AT), np.where(b.close[:, Plain.UNTIL] > b.open[:, 0], 1, -1)
def by_helper(d, sym, p):
    return np.full(len(d), 30), H.side(d.symbols[sym])
print(sys.version.split()[0])
for name, f in (("by_config", by_config), ("by_enum", by_enum), ("by_plain", by_plain), ("ma_object", Ma(20)), ("by_helper", by_helper)):
    St.register_signal(name)(f)
    w0 = St.Signal(f).describe(); w00 = St.Signal(f).describe()
    a = St.audit_signal(name, {}, "SPY", m)
    w1 = St.Signal(f).describe()
    print(f"{name}: passed {a.get('passed')} values {w0['values']} | same twice before asking {w0['sha'] == w00['sha']} | same after {w0['sha'] == w1['sha']} {str(a.get('reason') or '')[:120]}", flush=True)
    if w0["sha"] != w1["sha"]:
        print("    before", w0["code"], w0["carries"], "\n    after ", w1["code"], w1["carries"])
