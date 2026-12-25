import numpy as np
R="@V15_WORK@"
for t in ("dev-7656cc83daae04ed-539cf9a4","dev-f4fb874d4de38b6d-8c74ed16"):
    z=np.load(f"{R}/registry/vec/{t}.npz",allow_pickle=False); print(t)
    for k in z.files:
        a=z[k]; print("  ",k,a.dtype,a.shape, a[:4] if a.ndim else a, "nan",int(np.isnan(a).sum()) if a.dtype.kind=="f" else "", "nonzero", int((a!=0).sum()) if a.dtype.kind in "fbi" and a.ndim else "", "last", a[-2:] if a.ndim else "")
