"""SYNTHETIC. Plan 24 trade 4 by hand from the fixture's own price functions: short 1 x 499C (27 Nov), long 2 x 501P (26 Nov), 100 shares,
entered 2024-11-26 09:31; stop $30 a unit. P&L per minute on the legs' LAST KNOWN prints (bar ended at or before the minute)."""
import sys
sys.argv = [sys.argv[0], "0"]
sys.path.insert(0, "<scratch>/review2/engine2")
import diff_fast_plain as D
from datetime import date
d = date(2024, 11, 26)
last = {}
pr = sorted((p for p in D.prints if p[0] == d and ((p[2], p[3], p[4]) in ((499, "C", date(2024, 11, 27)), (501, "P", d)))), key=lambda p: p[1])
e_c = e_p = None
for m in range(571, 584):
    hm = D.fx.hm(m)
    for p in pr:
        if p[1] == hm: last[(p[2], p[3])] = (p[5], m)
    c, cm = last.get((499, "C"), (None, None)); q, qm = last.get((501, "P"), (None, None))
    s = D.spot(d, m - 571)  # close of the bar ending at minute m
    if m == 571: e_c, e_p, e_s = c, q, s
    opt = -100 * (c - e_c) + 200 * (q - e_p)
    sh = 100 * (s - e_s)
    print(f"{hm}: 499C {c} (bar end {D.fx.hm(cm)}), 501P {q} (bar end {D.fx.hm(qm)}), spot {s}: options {opt:+.2f}, shares {sh:+.2f}, with shares {opt + sh:+.2f}   stop -30: options only {'MET' if opt <= -30 else '-'}, with shares {'MET' if opt + sh <= -30 else '-'}")
