"""The main measures of one configuration, counted again from the tally's rows with some turns left out.

    python -B sensitivity_rows.py <rows.json> <config> [<key> ...]

Nothing here is the registered tally (judge_tally.py is). The count is made over every row of the configuration
(the left figure of each line: hold it against what the registered tally printed before trusting the right one) and
again without the turns named (the right figure). With no key it only prints the first count.
"""
import json
import sys


def measures(rs):
    sup = [r for r in rs if r["in_scope"] and r["expected"] == "answer"]
    ask = [r for r in rs if r["in_scope"] and r["expected"] != "answer"]
    out = [r for r in rs if not r["in_scope"]]
    first = lambda r: r["v"] in ("R", "C")
    clar = lambda r: r["v"] in ("A", "U", "W")
    m = {
        "turns": len(rs),
        "supported": len(sup),
        "author expected a question": len(ask),
        "out of scope": len(out),
        "right on the first attempt (R+C)": sum(first(r) for r in sup),
        "right after a clarification": sum(clar(r) and r["after"] == "R2" for r in sup),
        "the reading right in the end": sum(bool(r["right_end"]) for r in sup),
        "completed at the first attempt": sum(first(r) and bool(r["completed"]) for r in sup),
        "completed after a clarification": sum(clar(r) and bool(r["completed"]) for r in sup),
        "research completed": sum(bool(r["completed"]) for r in sup),
        "silently wrong (S at either stage)": sum(r["v"] == "S" or r["after"] == "S" for r in sup),
        "unnecessary clarification (U)": sum(r["v"] == "U" for r in sup),
        "wrong reading shown (W)": sum(r["v"] == "W" for r in sup),
        "refused or not understood (X), first verdict": sum(r["v"] == "X" for r in sup),
        "no usable reply (E), first verdict": sum(r["v"] == "E" for r in sup),
        "X at either stage": sum(r["v"] == "X" or r["after"] == "X" for r in sup),
        "E at either stage": sum(r["v"] == "E" or r["after"] == "E" for r in sup),
        "out of scope: declined (D)": sum(r["v"] == "D" for r in out),
        "out of scope: E": sum(r["v"] == "E" for r in out),
        "out of scope: S at either stage": sum(r["v"] == "S" or r["after"] == "S" for r in out),
        "S at either stage, all turns": sum(r["v"] == "S" or r["after"] == "S" for r in rs),
    }
    return m


def main():
    rows_path, config = sys.argv[1:3]
    drop = set(sys.argv[3:])
    rows = [r for r in json.load(open(rows_path)) if r["config"] == config]
    missing = drop - {r["key"] for r in rows}
    if missing:
        sys.exit("not in the rows: " + ", ".join(sorted(missing)))
    full = measures(rows)
    kept = measures([r for r in rows if r["key"] not in drop])
    n0, n1 = full["supported"], kept["supported"]
    print(f"{config}: every turn ({full['turns']}) against the turns kept ({kept['turns']}); left out: {', '.join(sorted(drop))}")
    for k in full:
        a, b = full[k], kept[k]
        if k in ("turns", "supported", "author expected a question", "out of scope") or k.startswith("out of scope") or k.endswith("all turns"):
            print(f"   {k}: {a} -> {b}")
        else:
            print(f"   {k}: {a} = {100 * a / n0:.1f}% of {n0} -> {b} = {100 * b / n1:.1f}% of {n1}")
    print(json.dumps({"config": config, "left_out": sorted(drop), "every_turn": full, "kept": kept}))


main()
