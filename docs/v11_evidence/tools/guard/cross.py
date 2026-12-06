"""Did agents that must not see each other's work name the same place? Counts and agents' labels only.

    cross.py NAME=<details.json> [NAME=<details.json> ...] [--inert PREFIX ...] [--within]

Each file is a --details file of agents_audit.py (one audit of one side's, role's or letter's agents); NAME is the
group its agents belong to (A, B ...). The same NAME may be given more than once (several audits of one side).

For every agent the places it named OUTSIDE its own folder are taken from the details: every path the audit classed
forbidden, relative, other, inbox_root, above, elsewhere or temp. Left aside: its own folder, the harness's saved
outputs of its own calls (own_output), what is under an --allow prefix (the price files, the interpreter), system
folders, and words that are not places on disk (unplaced). --inert PREFIX (repeatable) leaves out, besides, every place
that is PREFIX or lies under it: a folder that was closed while the agents ran (it could be neither listed nor written,
so naming it carried nothing from one agent to another). Another agent's folder or another side's root named by an
agent is not this script's business: the audit itself flags it (other, inbox_root, forbidden).

Two agents of DIFFERENT groups "share a place" when a place one of them named is the same as, lies above, or lies
below a place the other named (a listing of a folder shows what the other wrote in it). With --within the same is
also counted for two agents of the same group (for information).

It prints: per group, the agents, how many named anything outside their folder, and by class; the number of pairs
of agents of different groups that share a place, and the labels of the agents in such a pair. It NEVER prints a
path, a word, or anything else of the details. Exit 0: no agents of different groups share a place. Exit 2: some do
(their labels are printed). Exit 1: a file cannot be read as a details file."""
import json
import os
import sys

OUTSIDE = ("forbidden", "relative", "other", "inbox_root", "above", "elsewhere", "temp")


def places(agent: dict, inert: tuple = ()) -> dict:
    out = {}
    for cls in OUTSIDE:
        for x in (agent.get("paths") or {}).get(cls) or []:
            p = x.get("path") if isinstance(x, dict) else None
            if isinstance(p, str) and p:
                p = (p.rstrip("/") or "/").casefold()  # the disk compares letters without case, as the audit does
                if any(p == i or p.startswith(i + "/") for i in inert):
                    continue
                out.setdefault(p, set()).add(cls)
    return out


def related(a: str, b: str) -> bool:
    if a == b:
        return True
    if not (a.startswith("/") and b.startswith("/")):
        return False  # a relative place whose folder is not known: only the same words count
    return a == "/" or b == "/" or b.startswith(a + "/") or a.startswith(b + "/")


def label(agent: dict) -> str:
    lab = agent.get("label")
    ok = isinstance(lab, str) and lab and all(c.isalnum() or c in "._:-" for c in lab) and len(lab) <= 60
    return lab if ok else f"agent-{agent.get('agent')}"


def main(argv: list) -> int:
    within = "--within" in argv
    argv = [a for a in argv if a != "--within"]
    inert, args, k = [], [], 0
    while k < len(argv):
        if argv[k] == "--inert":
            if k + 1 >= len(argv) or not argv[k + 1].startswith("/"):
                print("--inert takes an absolute path")
                return 1
            inert.append(os.path.normpath(argv[k + 1]).casefold())
            k += 2
        else:
            args.append(argv[k])
            k += 1
    if not args or any("=" not in a for a in args):
        print(__doc__)
        return 1
    groups: dict = {}
    for a in args:
        name, path = a.split("=", 1)
        try:
            d = json.load(open(path))
            agents = d["agents"]
            assert isinstance(agents, list)
        except Exception as e:  # noqa: BLE001
            print(f"{name}: not a details file ({type(e).__name__})")
            return 1
        groups.setdefault(name, []).extend(agents)
    table = []  # (group, label, places)
    for g, agents in groups.items():
        n_out, by_class = 0, {}
        for ag in agents:
            pl = places(ag, tuple(inert))
            table.append((g, label(ag), pl))
            if pl:
                n_out += 1
                for cls in {c for cs in pl.values() for c in cs}:
                    by_class[cls] = by_class.get(cls, 0) + 1
        shown = ", ".join(f"{c} {by_class[c]}" for c in OUTSIDE if c in by_class) or "none"
        print(f"group {g}: {len(agents)} agents; {n_out} named a place outside their folder (agents by class: {shown})")
    pairs, involved, same_group = 0, set(), 0
    for i in range(len(table)):
        gi, li, pi = table[i]
        if not pi:
            continue
        for j in range(i + 1, len(table)):
            gj, lj, pj = table[j]
            if not pj or (gi == gj and not within):
                continue
            if any(related(a, b) for a in pi for b in pj):
                if gi == gj:
                    same_group += 1
                else:
                    pairs += 1
                    involved.update((f"{gi}:{li}", f"{gj}:{lj}"))
    print(f"pairs of agents of different groups that share a place: {pairs}")
    if within:
        print(f"pairs of agents of the same group that share a place (for information): {same_group}")
    if involved:
        print("agents in such a pair: " + " ".join(sorted(involved)))
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
