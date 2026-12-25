"""The same honest rule on the same market, audited again as in a new process each time: does the label stay? And how often honest rules without any edge of their exits or filters are accused. SYNTHETIC."""
from lib import *
import a6_exits_market as X
m = X.market(2, .004)
St.register_signal("half_hour")(X.half_hour)
s = St.normalise({"symbol": "SPY", "entry": {"type": "custom", "name": "half_hour"}, "exit": {"at": "15:55", "stop": {"kind": "pct", "value": 0.3}}})
v, mask = P.view(m, "development", "research")
said = []
for i in range(14):
    St._audits.clear()
    a = St.audit_signal("half_hour", {}, "SPY", v)
    said.append(St._knows_the_days(s, v, mask, a["_other"]))
print("knows_the_days over 14 audits of one rule on one market:", said)
