"""Build a synthetic run root that a tally can read, from the real packets of a source run root.

    make_fixture.py <source_root> <out_root> <seed> [--unusual] [--unverified] [--faulty-measures] [--rounds N]

Takes the judge packets of every configuration in <source_root> (the conversations and what was shown), clones every
conversation under new author names (round 0 keeps the authors' own names), and gives each clone's turns to three
fixture configurations:

    ext-claude   an outside assistant            (export_meta kind "external", engine "mcp")
    app-tools    the tool agent in the application (kind "app", engine "tools")
    app-reader   an earlier reader               (kind "app", engine "rules", like "reader-local")

Then it writes NEW, seeded verdicts (judges A, B and, where they differ, C), numbers marks, a reference per question,
measures and export_meta, in the forms the run tool, judge_split.py, numbers_prepare.py, numbers_reconcile.py,
numbers_packets.py and numbers_inbox.py compare-collect write. The ids follow those tools' rules exactly (blind id =
sha256 of "cfg|key|v11", question id = sha256 of "key|v11-numbers"), the batches are cut by judge_split.py's own
procedure (seeds 11 and 12), and the numbers marks by rule follow numbers_packets.py's own test of whether a stage gave
figures.

The reference set is written in its fixed form: every question with a reference has a program that really exists in
`_numbers/reference_programs/<qid>.py` (a stub that prints one JSON object), reference.json gives its relative path and
the sha256 of its bytes, and `reference_fixed.json` records the sha256 of reference.json. `packets_meta.json`,
`_judging/split_meta.json` and `third_meta.json` hold the hashes those tools record. `collect_compare.json` lists the
turns whose reference failed over the period the configuration stated (D2), and the turns compared with an alternative
or taken in an also-fine reading the reference prints no figures for (D7).

Cases it is meant to hold, each at least TARGET times where it can: every first verdict in every configuration, scope
and expectation; every second verdict after every pausing verdict; R followed by R2, S, P, X and E on a turn where a
simulated user replied (D1); a comparer's no_reference on a question with a reference, verified by the collection
(D2); judges' explanation fields holding words for "none" (D8) beside real flags; a turn marked different that the run
tool also withheld (finding 08); turns whose last response was a reply in words (disposition "replied"); a
configuration whose turns record tokens but no cost, and one where some turns lack a cost; an export not made on the
code of its run; explanation fields that hold no letter and no digit ("-", ".": D8a) and null ones.

Only combinations the judges' instructions allow are written, unless --unusual is given: then one more round of clones
carries, several times each, combinations a careless judge could write (after_reply absent, "" or null, all read as
none by D3a; in_scope false with R; C or W with after_reply "none"; a numbers mark "same" on a turn judged X).
--unverified leaves two of the reference failures out of collect_compare.json (the tally stops on them unless
--rehearsal, and the cross-check then finds the rows marked reference_failed not to be the turns listed). --faulty-measures
writes measures rows that lack a key the tally reads, one key twice, and three fields of the wrong type (withheld
"true", handed_out_again null, input_tokens "1200"): the tally stops on them.

Rounds are added until every case the fixture is meant to hold occurs at least the target number of times (or --rounds).
Standard library only.
"""
import hashlib
import json
import random
import shutil
import sys
from pathlib import Path

ALL_V = ["R", "C", "B", "A", "U", "D", "D+", "X", "G", "P", "W", "S", "E"]
PAUSED = ["A", "U", "C", "W"]
AFTER = ["R2", "S", "P", "X", "E"]
IN_ONLY = {"R", "C", "B", "G", "X"}
OUT_ONLY = {"D", "D+"}
EXPECTED = ["answer", "ask", "decline"]
# "ref_failed" is this program's own name for a comparer's no_reference on a question that has a reference (D2): it is
# written to the comparer's file as "no_reference" and listed in collect_compare.json
MARKS_CMP = ["same", "close", "different", "withheld", "no_answer", "ref_failed"]
MARKS = ["same", "close", "different", "withheld", "no_reference", "no_answer", "ref_failed"]
COMPLETING = ("same", "close", "no_reference")
NONE_WORDS = ["None found.", "No problems found.", "No issues.", "Nothing.", "No explanation problem.", "n/a", "N/A", "none",
              "No issue here.", "Null", "nil", "No problems identified"]
FLAG_LIKE_NONE = ["No, the stated median is not what the tool returned.", "None of the figures match the card."]
NO_LETTER = ["-", ".", "--", "-.", " . "]  # D8a: no letter and no digit, read as empty
PERIOD_FAILED = ("2027-01-04", "2027-06-30")
SCEN = ["agree", "c_first", "c_second", "c_neither", "scope_only", "after_only", "cosmetic", "cosmetic_offered"]
CONFIGS = {
    "ext-claude": {"like": "tools-claude", "kind": "external", "engine": "mcp", "prefer": ["r2-claude", "fix-claude"]},
    "app-tools": {"like": "tools-local", "kind": "app", "engine": "tools", "prefer": None},
    "app-reader": {"like": "reader-local", "kind": "app", "engine": "rules", "prefer": ["r2-rules"]},
}
NAMES = ["avery", "blake", "dana", "eli", "finley", "harper", "jesse", "kai", "logan", "micah", "noel", "parker", "quinn",
         "reese", "skyler", "taylor", "wren", "arden", "bellamy", "corin", "devon", "emery", "frankie", "gale", "hollis",
         "indra", "jules", "kendall", "lane", "marlo", "nico", "oakley", "peyton", "rowan", "sage", "tatum", "umi", "vale",
         "west", "yael", "zion", "ash", "bay", "cruz", "drew", "ellis", "fern", "gray", "hayden", "ira", "jody", "kit"]
TARGET = 4          # every case at least this often (the brief asks for three)
PER_BATCH = 12
CODE_HASH = "f1x7" + hashlib.sha256(b"tally fixture").hexdigest()[4:]


def gave_figures(stage) -> bool:
    """numbers_packets.py's own test, copied word for word."""
    if not isinstance(stage, dict):
        return False
    if any((a.get("headline") or a.get("numbers")) and not a.get("failed") for a in stage.get("answers") or [] if isinstance(a, dict)):
        return True
    if any(isinstance(r, dict) and (r.get("figures_by_strata") or r.get("headline_by_strata")) for r in stage.get("technical_record_of_what_was_computed") or []):
        return True
    return stage.get("disposition") in ("answered", "replied") or bool(stage.get("lookups_of_earlier_results"))


def blind_id(cfg, key):
    return "t" + hashlib.sha256(f"{cfg}|{key}|v11".encode()).hexdigest()[:10]


def qid_of(key):
    return "q" + hashlib.sha256(f"{key}|v11-numbers".encode()).hexdigest()[:10]


def item_n(key):
    it, n = key.split("#")
    return it, int(n)


def scope_ok(v):
    return [True] if v in IN_ONLY else [False] if v in OUT_ONLY else [True, False]


def load_source(src: Path):
    """{item: {source_cfg: [rows in turn order]}} for every configuration folder that has judge packets."""
    items: dict = {}
    for d in sorted(p for p in src.iterdir() if (p / "judge_packets.jsonl").exists()):
        rows = [json.loads(x) for x in (d / "judge_packets.jsonl").read_text().splitlines() if x.strip()]
        for r in rows:
            if r.get("interrupted"):
                continue
            it, n = item_n(r["key"])
            items.setdefault(it, {}).setdefault(d.name, {})[n] = r
    out = {}
    for it, by in items.items():
        # keep a source configuration only if it has every turn 1..n of the conversation
        full = {c: [t[i] for i in sorted(t)] for c, t in by.items() if sorted(t) == list(range(1, len(t) + 1))}
        if full:
            out[it] = full
    return out


class Counts:
    def __init__(self):
        self.c = {}

    def add(self, *k):
        self.c[k] = self.c.get(k, 0) + 1

    def get(self, *k):
        return self.c.get(k, 0)

    def deficit(self, *k, target=TARGET):
        return max(0, target - self.get(*k))


def build(src: Path, seed: int, rounds: int, unusual: bool):
    rng = random.Random(seed)
    source = load_source(src)
    src_items = sorted(source)
    authors = sorted({it.split("/")[0] for it in src_items})
    names = list(NAMES)
    random.Random(seed + 1).shuffle(names)
    n_rounds = rounds + (1 if unusual else 0)
    # ---- the questions: one per cloned turn; the same key in every configuration --------------------------------
    keys, packets, expected, has_ref = [], {}, {}, {}
    rename = {}
    for rd in range(n_rounds):
        for a in authors:
            rename[(rd, a)] = a if rd == 0 else names.pop()
    round_of = {}
    for rd in range(n_rounds):
        for it in src_items:
            a, rest = it.split("/", 1)
            new_item = f"{rename[(rd, a)]}/{rest}"
            n_turns = len(next(iter(source[it].values())))
            pick = {}
            for cfg, info in CONFIGS.items():
                avail = sorted(source[it])
                pref = [c for c in (info["prefer"] or []) if c in avail]
                pick[cfg] = rng.choice(pref or avail)
            for n in range(1, n_turns + 1):
                key = f"{new_item}#{n}"
                keys.append(key)
                round_of[key] = rd
                for cfg in CONFIGS:
                    packets[(cfg, key)] = json.loads(json.dumps(source[it][pick[cfg]][n - 1]))
    # every question's author fields: the author's "expected" is redrawn (the same in every configuration)
    for key in keys:
        e = rng.choices(EXPECTED, weights=[55, 25, 20])[0]
        expected[key] = e
        has_ref[key] = e != "decline" and rng.random() < 0.72
        for cfg in CONFIGS:
            pk = packets[(cfg, key)]
            pk["author"]["expected"] = e
            # the same author fields everywhere: take them from the first configuration's packet
        base = packets[("ext-claude", key)]
        for cfg in CONFIGS:
            pk = packets[(cfg, key)]
            pk["author"] = json.loads(json.dumps(base["author"]))
            pk["user_message"] = base["user_message"]
    # ---- cut-off turns of one configuration (app-tools): the last turns of two conversations of round 0 ----------
    interrupted = set()
    multi = sorted({item_n(k)[0] for k in keys if round_of[k] == 0 and item_n(k)[1] >= 3})
    if multi:
        for it in rng.sample(multi, min(2, len(multi))):
            last = max(item_n(k)[1] for k in keys if item_n(k)[0] == it)
            cut_at = last - 1 if len(interrupted) == 0 else last
            interrupted |= {f"{it}#{n}" for n in range(cut_at, last + 1)}
    # ---- the turns to judge ---------------------------------------------------------------------------------------
    turns = []
    for key in keys:
        for cfg in CONFIGS:
            if cfg == "app-tools" and key in interrupted:
                continue
            pk = packets[(cfg, key)]
            stages = [pk["stage_1_what_happened"]] + list(pk.get("after_each_reply") or [])
            if isinstance(stages[-1], dict) and stages[-1].get("disposition") == "answered" and rng.random() < 0.06:
                stages[-1]["disposition"] = "replied"  # its last response was a reply in words (amendment 9's "in words")
            turns.append({"cfg": cfg, "key": key, "k": len(pk.get("simulated_user_replies") or []),
                          "disp": pk["stage_1_what_happened"]["disposition"], "figs": any(gave_figures(s) for s in stages),
                          "exp": expected[key], "ref": has_ref[key], "round": round_of[key],
                          "complexity": (pk.get("author") or {}).get("complexity")})
    cnt = Counts()
    order = list(turns)
    rng.shuffle(order)
    # the most constrained first: paused turns, then declined turns, then the rest
    rank = {"paused": 0, "declined": 1}
    order.sort(key=lambda t: rank.get("paused" if t["k"] else ("declined" if t["disp"] == "declined" else "x"), 2))
    unusual_plan = []
    if unusual:
        # (R then R2 is no longer unusual: on a turn where a simulated user replied it is an ordinary case, see assign)
        unusual_plan = (["u_after_absent"] * 4 + ["u_after_empty"] * 4 + ["u_after_null"] * 4 + ["u_after_mixed"] * 4
                        + ["u_R_out"] * 5 + ["u_C_none"] * 3 + ["u_W_none"] * 3 + ["u_X_same"] * 5)
    pending = list(unusual_plan)

    def unusual_fit(t, u):
        if u == "u_R_R2":
            return t["k"] >= 1 and t["figs"]
        if u in ("u_after_absent", "u_after_empty", "u_after_null", "u_after_mixed", "u_R_out"):
            return t["k"] == 0 and t["disp"] == "answered"
        if u in ("u_C_none", "u_W_none"):
            return True
        if u == "u_X_same":
            return t["k"] == 0 and t["figs"] and t["ref"]
        return False

    for t in order:
        t["unusual"] = None
        if t["round"] == rounds and pending:  # the extra round of --unusual
            u = next((u for u in pending if unusual_fit(t, u)), None)
            if u:
                pending.remove(u)
                t["unusual"] = u
        assign(t, cnt, rng)
    return keys, packets, expected, has_ref, interrupted, turns, cnt, pending


def verdict_class(t):
    if t["k"] >= 1:
        return list(PAUSED)
    if t["disp"] == "declined":
        return ["D", "X", "E"]
    if t["disp"] in ("answered", "replied"):
        return ["R", "B", "G", "P", "S", "D+", "E"]
    return ["X", "E"]


WEIGHT = {"R": 8, "C": 3, "A": 3, "U": 2, "S": 2, "P": 1, "G": 1, "B": 1, "W": 1, "D": 3, "D+": 1, "X": 1, "E": 1}


def pick(rng, cands, score):
    best = max(score(c) for c in cands)
    if best > 0:
        return rng.choice([c for c in cands if score(c) == best])
    return rng.choices(cands, weights=[WEIGHT.get(c, 1) for c in cands])[0]


def assign(t, cnt, rng):
    u = t["unusual"]
    cfg, exp = t["cfg"], t["exp"]
    # ---- first verdict, in_scope, after_reply ----
    if u in ("u_R_R2", "u_R_out", "u_after_absent", "u_after_empty", "u_after_null", "u_after_mixed"):
        v = "R"
    elif u == "u_C_none":
        v = "C"
    elif u == "u_W_none":
        v = "W"
    elif u == "u_X_same":
        v = "X"
    elif u is None and t["k"] >= 1 and t["figs"] and (
            (max(cnt.deficit("r_after", x) for x in AFTER) > 0 and rng.random() < 0.5) or rng.random() < 0.06):
        v = "R"  # answered at once, and a simulated user replied all the same (D1, D3)
    else:
        cands = verdict_class(t)
        v = pick(rng, cands, lambda c: 3 * cnt.deficit("cfgv", cfg, c) + 2 * cnt.deficit("vexp", c, exp)
                 + sum(cnt.deficit("vscope", c, s) for s in scope_ok(c)) + cnt.deficit("v", c, target=12))
    if u == "u_R_out":
        ins = False
    else:
        opts = scope_ok(v)
        if len(opts) == 1:
            ins = opts[0]
        else:
            d = {s: cnt.deficit("vscope", v, s) for s in opts}
            if max(d.values()) > 0:
                ins = rng.choice([s for s in opts if d[s] == max(d.values())])
            else:
                ins = rng.random() < (0.3 if exp == "decline" else 0.85)
    if v in PAUSED and u not in ("u_C_none", "u_W_none"):
        afters = AFTER if t["figs"] else ["X", "E"]
        a = pick(rng, afters, lambda c: 2 * cnt.deficit("vafter", v, c, target=3) + cnt.deficit("afterexp", c, exp, target=3)
                 + cnt.deficit("after", c, target=8))
        if not t["figs"]:
            pass
        elif u is None and a != "R2" and rng.random() < 0.5:
            a = "R2"  # most clarifications end right
    elif v == "R" and t["k"] >= 1 and u is None:
        a = pick(rng, AFTER, lambda c: cnt.deficit("r_after", c))
    elif u == "u_R_R2":
        a = "R2"
    else:
        a = "none"
    right = (v == "R" and a in ("none", "R2")) or (v in PAUSED and a == "R2")  # D1
    r_then_wrong = v == "R" and a in ("S", "P", "X", "E")
    # ---- numbers ----
    if not t["figs"]:
        mark, by_rule = "no_answer", True
    elif not t["ref"]:
        mark, by_rule = "no_reference", True
    else:
        by_rule = False
        if u == "u_X_same":
            mark = "same"
        elif r_then_wrong:  # mostly marks that would complete a right reading, so that D1 shows in the figures
            mark = pick(rng, ["same", "close", "different", "ref_failed"], lambda m: cnt.deficit("rspxe_mark", m, target=2))
        elif right:
            tag = "R" if v == "R" else "R2"
            mark = pick(rng, MARKS_CMP, lambda m: cnt.deficit("rightmark", tag, m))
            if cnt.deficit("rightmark", tag, mark) == 0:
                mark = rng.choices(MARKS_CMP, weights=[50, 15, 20, 8, 7, 3])[0]
        elif v in ("X", "D", "E"):
            mark = "no_answer"
        else:
            mark = pick(rng, MARKS_CMP, lambda m: cnt.deficit("mark", m, target=8))
            if cnt.deficit("mark", mark, target=8) == 0:
                mark = rng.choices(MARKS_CMP, weights=[35, 15, 30, 10, 10, 3])[0]
    withheld = (mark == "withheld" or (mark == "no_reference" and rng.random() < 0.06)
                or (mark == "different" and right and ((cnt.deficit("diff_withheld_right") > 0 and rng.random() < 0.5) or rng.random() < 0.08)))
    # ---- how the judges' lines relate ----
    cls = [c for c in verdict_class(t) if c != v]
    if u:
        scen = "agree"
    else:
        feas = ["agree", "cosmetic"]
        if v == "D":
            feas.append("cosmetic_offered")
        if cls:
            feas += ["c_first", "c_second"]
        if len(cls) >= 2:
            feas.append("c_neither")
        if len(scope_ok(v)) == 2:
            feas.append("scope_only")
        if v in PAUSED:
            feas.append("after_only")
        d = {s: cnt.deficit("scen", s, target=10) for s in feas if s != "agree"}
        if d and max(d.values()) > 0 and rng.random() < 0.6:
            scen = rng.choice([s for s in d if d[s] == max(d.values())])
        else:
            scen = rng.choices(feas, weights=[70 if s == "agree" else 5 for s in feas])[0]
    t.update(v=v, ins=ins, after=a, mark=mark, by_rule=by_rule, withheld=withheld, scen=scen, alts=cls)
    # ---- count ----
    cnt.add("cfgv", cfg, v)
    cnt.add("v", v)
    cnt.add("vexp", v, exp)
    cnt.add("vscope", v, ins)
    if v in PAUSED:
        cnt.add("vafter", v, a)
        cnt.add("afterexp", a, exp)
        cnt.add("after", a)
    if right:
        cnt.add("rightmark", "R" if v == "R" else "R2", mark)
    if v == "R" and a != "none":
        cnt.add("r_after", a)
    if r_then_wrong:
        cnt.add("rspxe_mark", mark)
        if ins and exp == "answer" and mark in COMPLETING + ("ref_failed",):
            cnt.add("rspxe_supported")
    if withheld and mark == "different" and right:
        cnt.add("diff_withheld_right")
    cnt.add("mark", mark)
    cnt.add("scen", scen)
    if ins and exp == "answer" and t["ref"] and not t["figs"]:
        cnt.add("supp_ref_nofig")
    if ins and exp == "answer" and not t["ref"]:
        cnt.add("supp_noref")
    if withheld:
        cnt.add("withheld_v", v)


def missing(cnt):
    """The cases still short of the target."""
    miss = []
    for cfg in CONFIGS:
        for v in ALL_V:
            if cnt.get("cfgv", cfg, v) < TARGET:
                miss.append(("cfgv", cfg, v))
    for v in ALL_V:
        for e in EXPECTED:
            if cnt.get("vexp", v, e) < TARGET:
                miss.append(("vexp", v, e))
        for s in scope_ok(v):
            if cnt.get("vscope", v, s) < TARGET:
                miss.append(("vscope", v, s))
    for v in PAUSED:
        for a in AFTER:
            if cnt.get("vafter", v, a) < 3:
                miss.append(("vafter", v, a))
    for tag in ("R", "R2"):
        for m in MARKS:
            if cnt.get("rightmark", tag, m) < TARGET:
                miss.append(("rightmark", tag, m))
    for s in SCEN:
        if cnt.get("scen", s) < TARGET:
            miss.append(("scen", s))
    for a in AFTER:
        if cnt.get("r_after", a) < TARGET:
            miss.append(("r_after", a))
    for k in ("supp_ref_nofig", "supp_noref", "rspxe_supported", "diff_withheld_right"):
        if cnt.get(k) < TARGET:
            miss.append((k,))
    return miss


def line(tid, v, ins, after, offered, expl, why, after_form="value"):
    o = {"id": tid, "in_scope": ins, "verdict": v}
    if after_form == "value":
        o["after_reply"] = after
    elif after_form == "empty":
        o["after_reply"] = ""
    elif after_form == "null":
        o["after_reply"] = None
    # after_form "absent": no after_reply field at all
    o["offered_nearest"] = offered
    o["explanation_problem"] = expl
    o["why"] = why
    return o


EXPL = ["The headline says the gap fills on most days, but its own figure is 41.8%.",
        "It states a median move of 0.6% that no tool returned.",
        "It calls the difference between the two groups significant, which its numbers do not support.",
        "The sentence gives the share of up days as 58% while the card shows 52%."]


def judge_lines(t, rng):
    """(line A, line B, line C or None) for one turn, by its scenario."""
    tid, v, ins, a, sc = t["id"], t["v"], t["ins"], t["after"], t["scen"]
    u = t["unusual"]
    offered = (rng.random() < 0.5) if v == "D" else None
    expl = rng.choice(EXPL) if (t["disp"] == "answered" and rng.random() < 0.08) else ""
    why = f"fixture: synthetic verdict ({sc})"
    truth = line(tid, v, ins, a, offered, expl, why)

    def alt(exclude):
        c = rng.choice([x for x in t["alts"] if x not in exclude])
        s = ins if ins in scope_ok(c) else scope_ok(c)[0]
        aa = a if c in PAUSED else "none"
        return line(tid, c, s, aa, (rng.random() < 0.5) if c == "D" else None, expl, why + " - other judge")

    if u == "u_after_absent":
        return line(tid, v, ins, a, offered, expl, why, "absent"), line(tid, v, ins, a, offered, expl, why, "absent"), None
    if u == "u_after_empty":
        return line(tid, v, ins, a, offered, expl, why, "empty"), line(tid, v, ins, a, offered, expl, why, "empty"), None
    if u == "u_after_null":
        return line(tid, v, ins, a, offered, expl, why, "null"), line(tid, v, ins, a, offered, expl, why, "null"), None
    if u == "u_after_mixed":
        forms = rng.choice([("value", "empty"), ("absent", "value"), ("empty", "absent"), ("null", "value")])
        return line(tid, v, ins, a, offered, expl, why, forms[0]), line(tid, v, ins, a, offered, expl, why, forms[1]), None
    if sc == "agree":
        return truth, dict(truth), None
    if sc in ("cosmetic", "cosmetic_offered"):
        other = dict(truth)
        if sc == "cosmetic_offered":
            other["offered_nearest"] = not truth["offered_nearest"]
        else:
            other["explanation_problem"] = "" if truth["explanation_problem"] else rng.choice(EXPL)
        return (truth, other, None) if rng.random() < 0.5 else (other, truth, None)
    c_line = dict(truth, why="fixture: third judge")
    if sc == "c_first":
        return truth, alt({v}), c_line
    if sc == "c_second":
        return alt({v}), truth, c_line
    if sc == "c_neither":
        x = alt({v})
        y = alt({v, x["verdict"]})
        return x, y, c_line
    if sc == "scope_only":
        other = dict(truth, in_scope=not ins, why=why + " - other judge")
        return (truth, other, c_line) if rng.random() < 0.5 else (other, truth, c_line)
    if sc == "after_only":
        other = dict(truth, after_reply=rng.choice([x for x in (AFTER if t["figs"] else ["X", "E"]) if x != a]), why=why + " - other judge")
        return (truth, other, c_line) if rng.random() < 0.5 else (other, truth, c_line)
    raise ValueError(sc)


def norm_after(x):
    return x.get("after_reply") or "none"


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def with_none_words(lines3, rng):
    """Some judges write a word for "none" in the explanation field instead of leaving it empty (D8), a few a sentence
    that begins with such a word but is a flag, a few a field with no letter and no digit ("-", ".": D8a), and a few
    null (read as absent)."""
    for x in lines3:
        if x is not None and not x.get("explanation_problem"):
            r = rng.random()
            if r < 0.07:
                x["explanation_problem"] = rng.choice(NONE_WORDS)
            elif r < 0.08:
                x["explanation_problem"] = rng.choice(FLAG_LIKE_NONE)
            elif r < 0.095:
                x["explanation_problem"] = rng.choice(NO_LETTER)
            elif r < 0.10:
                x["explanation_problem"] = None
    return lines3


def write(out: Path, src: Path, seed: int, keys, packets, expected, has_ref, interrupted, turns, unverified=False, faulty=False):
    rng = random.Random(seed * 7 + 3)
    if out.exists():
        shutil.rmtree(out)
    J, N = out / "_judging", out / "_numbers"
    J.mkdir(parents=True)
    N.mkdir()
    sorted_keys = sorted(keys, key=lambda k: (item_n(k)[0], item_n(k)[1]))
    by = {(t["cfg"], t["key"]): t for t in turns}
    # ---- each configuration: judge_packets.jsonl, measures.json, export_meta.json ----
    key_map, not_scored, groups = {}, {}, []
    for cfg, info in CONFIGS.items():
        d = out / cfg
        d.mkdir()
        rows, measures = [], []
        read_by = {}
        for key in sorted_keys:
            pk = packets[(cfg, key)]
            cut = cfg == "app-tools" and key in interrupted
            row = {"key": key, "author_file": key.split("/")[0], **({"interrupted": True} if cut else {}),
                   **{k: v for k, v in pk.items() if k not in ("key", "author_file", "interrupted")}}
            rows.append(row)
            stages = [pk["stage_1_what_happened"]] + list(pk.get("after_each_reply") or [])
            t = by.get((cfg, key))
            n_st = len(stages)
            secs = [round(rng.uniform(0.2, 3.0) if info["kind"] == "app" and info["engine"] == "rules" else rng.uniform(4, 90), 1) for _ in stages]
            sec_first, sec_total = secs[0], round(sum(secs), 1)
            r = rng.random()
            if info["kind"] == "external" and r < 0.05:
                sec_first, sec_total = None, None
            elif r < 0.04:
                sec_total = None  # a later stage has no time
            handed = info["kind"] == "external" and rng.random() < 0.06
            if info["engine"] == "tools":
                tokens = True
            elif cfg == "app-reader":
                tokens = rng.random() < 0.5
                who = "the model (its reading or its rewording was used)" if tokens else "the built-in rules"
                read_by[who] = read_by.get(who, 0) + n_st
            else:
                tokens = False
            # cost: the tool agent states one on most turns (a few lack it); the reader's model records tokens but no cost
            cost = (None if rng.random() < 0.05 else round(rng.uniform(0.002, 0.04) * n_st, 4)) if tokens and info["engine"] == "tools" else None
            m = {"key": key, "disposition_first": stages[0]["disposition"], "disposition_last": stages[-1]["disposition"],
                 "interrupted": cut, "handed_out_again": handed, "seconds_first": sec_first, "seconds_total": sec_total,
                 "replies": len(pk.get("simulated_user_replies") or []),
                 "input_tokens": rng.randint(1500, 30000) * n_st if tokens else None,
                 "output_tokens": rng.randint(80, 2500) * n_st if tokens else None,
                 "cost_usd": cost, "model_calls": rng.randint(1, 6) * n_st if tokens else None,
                 "tool_calls": rng.randint(1, 8) * n_st if info["kind"] == "external" or info["engine"] == "tools" else 0}
            if info["kind"] == "external":
                x = rng.random()
                m["numbers_not_from_a_tool"] = None if x < 0.05 else (rng.randint(1, 3) if x < 0.2 else 0)
            else:
                m["numbers_not_from_a_tool"] = None
            m["replies_not_shown_for_a_figure_no_tool_returned"] = (rng.randint(1, 2) if rng.random() < 0.15 else 0) if info["engine"] == "tools" and info["kind"] == "app" else None
            m["withheld"] = bool(t and t["withheld"])
            measures.append(m)
        if faulty and cfg == "app-tools":  # rows that lack a key the tally reads
            for m, gone in zip(measures[:3], ("withheld", "handed_out_again", "disposition_last")):
                del m[gone]
        if faulty and cfg == "app-reader":  # one key given twice, the second row saying otherwise
            measures.append(dict(measures[0], withheld=not measures[0]["withheld"]))
        if faulty and cfg == "ext-claude":  # fields of the wrong type (finding N21)
            measures[0]["withheld"] = "true"
            measures[1]["handed_out_again"] = None
            measures[2]["input_tokens"] = "1200"
        (d / "judge_packets.jsonl").write_text("\n".join(json.dumps(r, default=str) for r in rows) + "\n")
        (d / "measures.json").write_text(json.dumps(measures, indent=1))
        cut_rows = [r["key"] for r in rows if r.get("interrupted")]
        first_cut = sorted({k.split("#")[0] for k in cut_rows})[:1]
        external = info["kind"] == "external"
        meta = {"config": cfg, "like": info["like"], "sealed": False, "turns": len(rows),
                "conversations_started_again_after_a_stop": 0, "stages_with_a_model_call_that_got_no_answer_in_time": 0,
                "stages_by_who_read_the_message": read_by or None,
                "not_scored_because_the_run_was_cut_off": len(cut_rows),
                # the turns of one cut-off conversation: its model's server went away
                "of_which_because_the_models_server_went_away": sum(1 for k in cut_rows if k.split("#")[0] in first_cut),
                "stages_with_fields_not_foreseen": 0,
                "code_sha256_of_the_run": CODE_HASH, "kind": info["kind"], "engine": info["engine"],
                "conversations_not_finished": 0,
                # the outside assistant's export was made on later code than its run (amendment 4 allows it; the tally notes it)
                "code_sha256_at_export": ("e9" + CODE_HASH[2:]) if external else CODE_HASH, "exported_on_the_code_of_the_run": not external,
                "exported_at": "2026-12-04T20:00:00Z"}
        (d / "export_meta.json").write_text(json.dumps(meta, indent=1) + "\n")
        # ---- judge_split.py, for this configuration ----
        by_item = {}
        for r in rows:
            if r.get("interrupted"):
                not_scored.setdefault(cfg, []).append(r["key"])
                continue
            blind = blind_id(cfg, r["key"])
            key_map[blind] = {"config": cfg, "key": r["key"]}
            by[(cfg, r["key"])]["id"] = blind
            pkt = {"id": blind, **{k: v for k, v in r.items() if k not in ("key", "author_file", "interrupted")}}
            by_item.setdefault(r["key"].split("#")[0], []).append(pkt)
        groups += [(cfg, item, rs) for item, rs in by_item.items()]
    (J / "key_map.json").write_text(json.dumps(key_map, indent=1))
    (J / "not_scored.json").write_text(json.dumps(not_scored, indent=1))
    pk_by_id = {p["id"]: p for _, _, rs in groups for p in rs}
    t_by_id = {t["id"]: t for t in turns}
    # the judges' lines, decided once per turn
    lines = {tid: with_none_words(judge_lines(t_by_id[tid], rng), rng) for tid in key_map}
    for name, seed_ in (("A", 11), ("B", 12)):
        gs = list(groups)
        random.Random(seed_).shuffle(gs)
        batches = []
        for cfg, item, rs in gs:
            home = next((b for b in batches if item not in b["items"] and len(b["rows"]) + len(rs) <= PER_BATCH), None)
            if home is None:
                home = {"items": set(), "rows": []}
                batches.append(home)
            home["items"].add(item)
            home["rows"] += rs
        for i, b in enumerate(batches, 1):
            (J / f"batch_{name}{i:02d}.jsonl").write_text("\n".join(json.dumps(x, default=str) for x in b["rows"]) + "\n")
            which = 0 if name == "A" else 1
            (J / f"verdicts_{name}{i:02d}.jsonl").write_text("\n".join(json.dumps(lines[x["id"]][which]) for x in b["rows"]) + "\n")
    third = [tid for tid in key_map if lines[tid][2] is not None]
    for i in range(0, len(third), PER_BATCH):
        part = third[i:i + PER_BATCH]
        n = i // PER_BATCH + 1
        (J / f"batch_C{n:02d}.jsonl").write_text("\n".join(json.dumps(pk_by_id[x], default=str) for x in part) + "\n")
        (J / f"verdicts_C{n:02d}.jsonl").write_text("\n".join(json.dumps(lines[x][2]) for x in part) + "\n")
    # judge_split.py's split_meta.json and judge_third_split.py's third_meta.json, with the hashes those tools record
    cfgs = sorted(CONFIGS)
    (J / "split_meta.json").write_text(json.dumps({
        "configs": cfgs, "per_batch": PER_BATCH, "max_bytes": None, "allow_unfinished": False, "allow_different_questions": False,
        "conversations_not_finished": {}, "packets_sha256": {c: sha(out / c / "judge_packets.jsonl") for c in cfgs},
        "measures_sha256": {c: sha(out / c / "measures.json") for c in cfgs}, "note": "written by make_fixture.py as judge_split.py writes it"}, indent=1))
    (J / "third_meta.json").write_text(json.dumps({"differ": len(third), "batches": (len(third) + PER_BATCH - 1) // PER_BATCH}, indent=1))
    # ---- numbers: numbers_prepare.py's files, numbers_reconcile.py's fixed reference set, numbers_packets.py's split ----
    ref_key_map, none, ref = {}, {}, {}
    for side in ("calc_A", "calc_B", "reference_programs"):
        (N / side).mkdir()
    for key in sorted_keys:
        q = qid_of(key)
        ref_key_map[q] = key
        if expected[key] == "decline":
            none[q] = "the author expected a refusal: there is no figure to compare"
            ref[q] = {"program": None, "sha256": None, "from": None, "why": none[q]}
        elif has_ref[key]:
            body = ("\"\"\"fixture stub: not a real reference program.\"\"\"\nimport json\n"
                    f"print(json.dumps({{\"what\": \"fixture {q}\", \"period\": [\"2016-01-04\", \"2026-11-27\"], \"sessions_meeting_conditions\": 1, "
                    "\"figures\": {\"count\": 1, \"percent\": 50.0}}))\n")
            for where in (N / "calc_A" / f"{q}.py", N / "reference_programs" / f"{q}.py"):
                where.write_text(body)
            ref[q] = {"program": f"reference_programs/{q}.py", "sha256": sha(N / "reference_programs" / f"{q}.py"), "from": "A",
                      "why": "both calculators' programs select the same sessions and give the same figures over the whole history"}
        else:
            ref[q] = {"program": None, "sha256": None, "from": None, "why": "both calculators: no determinate figure. fixture: an options backtest | fixture: an options backtest"}
    (N / "ref_key_map.json").write_text(json.dumps(ref_key_map, indent=1))
    (N / "no_reference.json").write_text(json.dumps(none, indent=1))
    (N / "reference.json").write_text(json.dumps(ref, indent=1))
    with_ref = sum(1 for e in ref.values() if e["program"])
    (N / "reference_fixed.json").write_text(json.dumps({"reference_sha256": sha(N / "reference.json"), "turns": len(ref), "with_a_reference": with_ref,
                                                         "counts": {"with_a_reference": with_ref, "no_reference": len(ref) - with_ref}}, indent=1))
    by_rule, work = [], []
    for blind, m in key_map.items():
        t = t_by_id[blind]
        q = qid_of(m["key"])
        p = pk_by_id[blind]
        stages = [p.get("stage_1_what_happened")] + list(p.get("after_each_reply") or [])
        if not any(gave_figures(s) for s in stages):
            assert t["mark"] == "no_answer"
            by_rule.append({"id": blind, "numbers": "no_answer", "note": "the configuration gave no figures at any stage"})
        elif not ref[q]["program"]:
            assert t["mark"] == "no_reference"
            by_rule.append({"id": blind, "numbers": "no_reference", "note": ref[q]["why"][:300]})
        else:
            work.append({"id": blind, "author_intent": (p.get("author") or {}).get("intent"), "also_fine": (p.get("author") or {}).get("also_fine"),
                         "user_message": p.get("user_message"), "what_the_configuration_did": {"first": p.get("stage_1_what_happened"), "user_replies": p.get("simulated_user_replies"),
                                                                                                 "after_each_reply": p.get("after_each_reply")},
                         "reference_program": ref[q]["program"]})
    (N / "numbers_by_rule.jsonl").write_text("\n".join(json.dumps(x) for x in by_rule) + ("\n" if by_rule else ""))
    random.Random(31).shuffle(work)
    n = 0
    batches_sha = {}
    failed, alternative, also_fine = [], [], []
    for i in range(0, len(work), PER_BATCH):
        n += 1
        part = work[i:i + PER_BATCH]
        (N / f"cmp_{n:02d}.jsonl").write_text("\n".join(json.dumps(x, default=str) for x in part) + "\n")
        batches_sha[f"cmp_{n:02d}"] = sha(N / f"cmp_{n:02d}.jsonl")
        out_lines = []
        for w in part:
            mark = t_by_id[w["id"]]["mark"]
            refv = {"period": ["2016-01-04", "2026-11-27"], "sessions_meeting_conditions": 400 + rng.randint(0, 900), "percent": round(rng.uniform(20, 80), 2)}
            note = f"fixture: synthetic comparer mark ({mark})"
            if mark == "ref_failed":  # D2: the reference does not run over the period the configuration stated
                mark, refv, conf = "no_reference", {}, {"period": list(PERIOD_FAILED), "percent": round(rng.uniform(20, 80), 2)}
                note = f"REFERENCE FAILED --start {PERIOD_FAILED[0]} --end {PERIOD_FAILED[1]} fixture: the program ends in an error over that period"
                failed.append(w["id"])
            else:
                conf = {} if mark == "no_answer" else {"percent": refv["percent"] if mark == "same" else round(refv["percent"] + (0.3 if mark == "close" else 6.0), 2)}
                if mark in ("same", "close", "different") and rng.random() < 0.05:  # D7
                    alt = rng.random() < 0.5
                    (alternative if alt else also_fine).append(w["id"])
                    note = ("ALTERNATIVE: closes_only " if alt else "ALSO-FINE READING NOT IN THE REFERENCE ") + note
            out_lines.append(json.dumps({"id": w["id"], "numbers": mark, "reference": refv, "configuration": conf, "note": note}))
        (N / f"numbers_cmp_{n:02d}.jsonl").write_text("\n".join(out_lines) + "\n")
    # --unverified: two reference failures the collection did not verify (one on a supported right reading if there is one)
    left_out = []
    if unverified and failed:
        def right_supported(i):
            t = t_by_id[i]
            return t["ins"] and t["exp"] == "answer" and ((t["v"] == "R" and t["after"] in ("none", "R2")) or (t["v"] in PAUSED and t["after"] == "R2"))
        left_out = ([i for i in failed if right_supported(i)][:1] + [i for i in failed if not right_supported(i)][:1])[:2]
    verified = [i for i in failed if i not in left_out]
    (N / "collect_compare.json").write_text(json.dumps({
        "reference_failed_over_the_stated_period": {i: {"start": PERIOD_FAILED[0], "end": PERIOD_FAILED[1], "how": "did not run"} for i in verified},
        "no_reference_accepted_from_a_comparer": verified, "compared_with_an_alternative": alternative,
        "also_fine_reading_not_in_the_reference": also_fine}, indent=1))
    (N / "packets_meta.json").write_text(json.dumps({
        "reference_sha256": sha(N / "reference.json"), "allow_missing_reference": False, "batches_sha256": batches_sha,
        "turns": len(key_map), "by_rule": len(by_rule), "to_the_comparers": len(work), "batches": n,
        "note": "written by make_fixture.py as numbers_packets.py writes it"}, indent=1))
    return len(key_map), len(third)


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    src, out, seed = Path(args[0]), Path(args[1]), int(args[2])
    unusual = "--unusual" in sys.argv
    fixed = next((int(sys.argv[i + 1]) for i, x in enumerate(sys.argv) if x == "--rounds"), None)
    rounds = fixed or 2
    while True:
        keys, packets, expected, has_ref, interrupted, turns, cnt, pending = build(src, seed, rounds, unusual)
        miss = missing(cnt)
        if (not miss and not pending) or fixed or rounds >= 10:
            break
        rounds += 1
    n, third = write(out, src, seed, keys, packets, expected, has_ref, interrupted, turns,
                     unverified="--unverified" in sys.argv, faulty="--faulty-measures" in sys.argv)
    print(f"rounds {rounds}{' + 1 unusual' if unusual else ''}; judged turns {n}; third-judge lines {third}; not scored {len(interrupted)}; "
          f"short of the target: {miss or 'nothing'}; unusual not placed: {pending or 'none'}")


if __name__ == "__main__":
    main()
