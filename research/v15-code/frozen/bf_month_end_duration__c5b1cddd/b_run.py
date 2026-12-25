# families 2 and 3: the auction cycle in bonds and in SPY. usage: b_run.py check | bond | bondvar | equity | equityvar | tables
import sys; sys.path.insert(0, "@V15_WORK@/work/bond-flow")
import numpy as np, polars as pl, v15kit as K, bf
from b_register import FAM2, PRIMARY2, VAR2, FAM3, PRIMARY3, VAR3
TERM = {"2y": (1.9, 2.1), "3y": (2.9, 3.1), "5y": (4.7, 5.3), "7y": (6.7, 7.3), "10y": (9.0, 10.2), "20y": (19.0, 20.6), "30y": (28.0, 30.7)}


def auctions(term):
    """unique auction dates of nominal fixed-rate issues with that remaining term, and the date each was announced (the later one if two share a day)"""
    a = pl.read_parquet(bf.HERE / "auctions_dev.parquet").filter((pl.col("inflation_index_security") != "Yes") & (pl.col("floating_rate") != "Yes")).with_columns(((pl.col("maturity_date") - pl.col("issue_date")).dt.total_days() / 365.25).alias("yrs"))
    a = a.filter((pl.col("yrs") >= TERM[term][0]) & (pl.col("yrs") <= TERM[term][1])).group_by("auction_date").agg(pl.col("announcemt_date").max(), pl.col("offering_amt").sum()).sort("auction_date")
    return a["auction_date"].to_numpy().astype("datetime64[D]"), a["announcemt_date"].to_numpy().astype("datetime64[D]"), a["offering_amt"].to_numpy()


def position(d, ad, an, hold, short_before=0):
    """+1 on the `hold` rows after the auction row; -1 on the rows after max(auction row - short_before, announcement row) up to and including the auction row. Every row is known at the close before it."""
    i = np.searchsorted(d, ad); keep = (i < d.size); i, an, ad = i[keep], an[keep], ad[keep]; ok = d[i] == ad; i, an = i[ok], an[ok]; j = np.searchsorted(d, an, side="left"); p = np.zeros(d.size)
    if short_before:
        for a, b in zip(i, j): s = max(a - short_before, b); p[max(s, 0) + 1:a + 1] = -1
    for a in i: p[a + 1:a + 1 + hold] = 1
    return p, i


def quarter(d): return d.astype("datetime64[M]").astype(int) // 3


def bond(spec, kind, P=None, extra=None, note=""):
    P = P or bf.bonds(); xs = P[spec["instrument"] + ".xs"]; d = P["dates"]; ad, an, _ = auctions(spec["auction"]); k0 = np.flatnonzero(np.isfinite(xs))[0]; p, i = position(d, ad, an, spec["hold"], spec["short_before"]); k = np.arange(k0, d.size)
    v = bf.vectors(d[k], xs[k], p[k], quarter(d[k]), bf.COST[spec["instrument"]]); return K.evaluate_series(bf.TEAM, FAM2, spec, d[k], v["net"], v["bench"], gross=v["gross"], net2x=v["net2x"], net4x=v["net4x"], traded=v["traded"], kind=kind, bets=int(((i >= k0) & (i < d.size - 1)).sum()), audit_result={"passed": True, "note": "calendar only, no price input; the before leg starts at the announcement"}, extra=extra, note=note)


def spy():
    S = K.load_daily(("SPY",)); B = K.load_bonds((10,)); d = S["dates"]; ext = K.ext("part1/fed_h15_treasury_cmt").sort("date"); m3 = ext["m3"].to_numpy().astype(float); q = np.isfinite(m3); md, m3 = ext["date"].to_numpy().astype("datetime64[D]")[q], m3[q]
    gap = np.concatenate([[np.nan], np.diff(d).astype(float)]); pr = np.concatenate([[np.nan], m3[np.maximum(np.searchsorted(md, d[:-1], side="right") - 1, 0)]]); return d, S["SPY.cc"] - pr / 100 * gap / 365


def equity(spec, kind, extra=None, note=""):
    d, xs = spy(); y = d.astype("datetime64[Y]").astype(int) + 1970; ad, an, _ = auctions(spec["auction"]); ay = ad.astype("datetime64[Y]").astype(int) + 1970; q = (ay >= spec["from_year"]) & (ay <= spec["to_year"]); ad, an = ad[q], an[q]
    k = (y >= spec["from_year"]) & (y <= spec["to_year"]) & np.isfinite(xs); d, xs = d[k], xs[k]; p, i = position(d, ad, an, spec["hold"], spec["short_before"]); b = None
    if not spec["short_before"]: before = np.zeros(d.size); [np.add.at(before, np.arange(max(a - spec["hold"] + 1, 0), a + 1), 1.0) for a in i]; b = before * xs * 1e4
    v = bf.vectors(d, xs, p, quarter(d), bf.COST["SPY"], b); return K.evaluate_series(bf.TEAM, FAM3, spec, d, v["net"], v["bench"], gross=v["gross"], net2x=v["net2x"], net4x=v["net4x"], traded=v["traded"], kind=kind, bets=int((i < d.size - 1).sum()), audit_result={"passed": True, "note": "calendar only, no price input"}, extra=extra, note=note)


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "check":
        P = bf.bonds(); d = P["dates"]
        for t in TERM:
            ad, an, sz = auctions(t); p, i = position(d, ad, an, 5, 5); r = d >= np.datetime64("1981-09-02"); print(t, "auctions", ad.size, "since 1981-09", int((ad >= np.datetime64("1981-09-02")).sum()), "since 2009", int((ad >= np.datetime64("2009-01-01")).sum()), "first", ad[0], "| long rows", int((p[r] > 0).sum()), "short rows", int((p[r] < 0).sum()), "overlaps", int((np.diff(i) < 5).sum()))
        ad, an, sz = auctions("10y"); p, i = position(d, ad, an, 5, 5); q = i[-3:]; [print(d[a], [f"{d[j]}:{int(p[j])}" for j in range(a - 6, min(a + 7, d.size))]) for a in q]
        ds, xs = spy(); print("SPY", ds[0], ds[-1], "nan", int((~np.isfinite(xs)).sum()))
    if mode == "bond": bf.show(bond(PRIMARY2, "primary"))
    if mode == "bondvar":
        for s in VAR2:
            if s["instrument"] not in ("IEF", "TLT"): bf.show(bond(s, "variation"))
    if mode == "equity": bf.show(equity(PRIMARY3, "primary"))
    if mode == "equityvar":
        for s in VAR3: bf.show(equity(s, "variation"))
    if mode == "tables":
        for f in (FAM2, FAM3):
            print(f)
            for u in ("net", "excess"): [print("  ", u, r["family_p"], r["kind"], {k: v for k, v in r["spec"].items() if k != "rule"}, "p", r["p"], "p_exc", r["p_exc"]) for r in K.family_table(f, use=u)]
