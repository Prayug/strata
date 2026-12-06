"""After an unlock: was anything made at the closed levels while the lock was on?

    closed_check.py <scratch> <inbox_root> [<inbox_root> ...]      (the roots that were given to lock.sh)

lock.sh records every entry of the levels it closes (the scratch folder, `v11`, `v11/inbox` and every folder between
`v11/inbox` and a root) in `<scratch>/v11/guard/lock_state.txt`, which unlock.sh renames `lock_state.txt.last`. This
lists those levels again and prints the number of entries that were not there when the lock was set (and their names,
which are folder and file names of the developer's own), and for each root the number of folders in it. Exit 0 when
nothing was made, 2 when something was. It opens no file but the lock's state."""
import os
import sys
from pathlib import Path

if len(sys.argv) < 3:
    sys.exit(__doc__)
S = Path(sys.argv[1]).resolve()
roots = [Path(x).resolve() for x in sys.argv[2:]]
last = S / "v11" / "guard" / "lock_state.txt.last"
if not last.exists():
    sys.exit(f"No {last.name} in the guard folder: run this after unlock.sh.")
state = {line.partition(" ")[2] for line in last.read_text().splitlines()}
IN = S / "v11" / "inbox"
way = {S, S / "v11", IN}
for r in roots:
    if IN not in r.parents:
        sys.exit(f"{r.name} does not lie under the inbox.")
    p = r
    while p != IN:
        way.add(p)
        p = p.parent
new = [str(q / n).replace(str(S), "S") for q in sorted(way) if q not in roots for n in os.listdir(q) if str(q / n) not in state]
print("entries at the closed levels that were not there at the lock:", len(new), new[:20])
for r in roots:
    print(r.name, "- folders in the root:", len(os.listdir(r)))
sys.exit(2 if new else 0)
