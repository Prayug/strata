"""The basket: several daily records held together at sizes fixed beforehand. Pure arithmetic: reads no file, holds no date, fits nothing.

records  {trial id: (dates, net, excess)}  bp of the member's own capital, one row per day its record has, NaN = no result that day (counts as idle, 0).
spec     {"members": [{"id", "group", "calendar"}], "scale": {id: units of the member's capital held per unit of the basket's capital}}
         calendar true: the member's dates are New York business days. The basket's days are all weekdays on which at least one such member has a row
         (no member marked: every weekday on which anybody has a row).
A row whose date is not a day of the basket (a weekend or a New York holiday for coins, bonds, currencies) is ADDED to the next day of the basket.
Before its first row a member contributes 0 and nobody takes its share. A member without any record is treated the same way and named in "missing": the caller must report it.
Rows later than the basket's last day are not lost silently: see "unassigned".
"""
import numpy as np


def combine(records, spec):
    ids = [m["id"] for m in spec["members"]]
    if len(set(ids)) != len(ids) or not ids: raise ValueError("members must be distinct and at least one")
    if any(i not in spec["scale"] for i in ids): raise KeyError(f"no size for {[i for i in ids if i not in spec['scale']]}")
    missing = [i for i in ids if i not in records]; here = [i for i in ids if i in records]; rec = {}
    if not here: raise KeyError("no member has a record")
    for i in here:
        d, n, e = (np.asarray(records[i][0], "datetime64[D]"), np.asarray(records[i][1], float), np.asarray(records[i][2], float))
        if not (d.size == n.size == e.size) or (np.diff(d.astype(np.int64)) <= 0).any(): raise ValueError(f"{i}: one row per day, dates increasing")
        rec[i] = (d, n, e)
    clock = [m["id"] for m in spec["members"] if m.get("calendar") and m["id"] in rec] or here
    days = np.unique(np.concatenate([rec[i][0] for i in clock])); days = days[np.is_busday(days)]; T, N = days.size, len(ids)
    net, exc, has, unassigned = np.zeros((T, N)), np.zeros((T, N)), np.zeros((T, N), bool), {}
    for j, i in enumerate(ids):
        if i in missing: unassigned[i] = 0; continue
        d, n, e = rec[i]; r = np.searchsorted(days, d, side="left"); k = r < T; w = float(spec["scale"][i])
        np.add.at(net[:, j], r[k], w * np.nan_to_num(n[k])); np.add.at(exc[:, j], r[k], w * np.nan_to_num(e[k])); has[r[k], j] = True; unassigned[i] = int((~k).sum())
    return {"dates": days, "net": net.sum(1), "excess": exc.sum(1), "members": ids, "groups": [m["group"] for m in spec["members"]], "missing": missing,
            "net_by_member": net, "excess_by_member": exc, "contributions": {i: net[:, j] for j, i in enumerate(ids)}, "has_row": has, "unassigned": unassigned}


def only(spec, keep):
    """The same scales, fewer members (for leave-one-out lines). Nothing is rescaled."""
    return {**spec, "members": [m for m in spec["members"] if keep(m)]}


def equal_risk(records, members, first, last, target=0.10, ann=252.0):
    """The fixed construction. Share of a member = 1 / (number of groups x members of its group). Its scale = share / its own yearly volatility over the rows of its record between
    `first` and `last` on the basket's calendar (idle days 0, from its own first row on). One common factor then brings the whole to `target` yearly volatility over the same days."""
    one = combine(records, {"members": members, "scale": {m["id"]: 1.0 for m in members}}); d = one["dates"]; inside = (d >= np.datetime64(first)) & (d <= np.datetime64(last)); groups = [m["group"] for m in members]; G = len(set(groups)); vol, share, begun = {}, {}, {}
    if one["missing"]: raise KeyError(f"sizes need every member's record: {one['missing']}")
    for j, m in enumerate(members):
        k = inside & (d >= np.asarray(records[m["id"]][0], "datetime64[D]")[0]); x = one["net_by_member"][k, j] / 1e4; vol[m["id"]] = float(x.std(ddof=1) * np.sqrt(ann)); begun[m["id"]] = [str(d[k][0]), int(k.sum())]; share[m["id"]] = 1.0 / (G * groups.count(m["group"]))
    raw = sum(share[m["id"]] / vol[m["id"]] * one["net_by_member"][:, j] for j, m in enumerate(members)); common = target / float((raw[inside] / 1e4).std(ddof=1) * np.sqrt(ann))
    return {"scale": {i: common * share[i] / vol[i] for i in vol}, "share": share, "volatility": vol, "volatility_from": begun, "common_factor": common, "raw_volatility": target / common}
