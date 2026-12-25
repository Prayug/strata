import os
f = os.path.join("@V15_WORK@/work/band-gap", "bg.py"); s = open(f).read()
a = 'v = np.where(m <= r["fill"], r["epx"], v); return np.where((m > r["xm"]) | ((r["why"] == 1) & (m >= r["xm"])), r["xpx"], v)'; assert s.count(a) == 1
s = s.replace(a, 'v = np.where((m > r["xm"]) | ((r["why"] == 1) & (m >= r["xm"])), r["xpx"], v); return np.where(m <= r["fill"], r["epx"], v)   # corrected 16:55: before, a trade stopped inside its entry minute lost its loss when that minute was a mark'); open(f, "w").write(s); print("bg.py corrected")
