"""Instrument specifications (built in and user-added) and the contract-month arithmetic (design section 1)."""
from __future__ import annotations

import json
from dataclasses import asdict, fields, replace
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from strata.futures import types as T


def _user_file(store):
    return None if store is None else store.root.joinpath(*T.SPECS_FILE)


def _from_json(root: str, d: dict) -> T.InstrumentSpec:
    names = {f.name for f in fields(T.InstrumentSpec)}
    kw = {k: v for k, v in d.items() if k in names}
    kw["root"] = root
    if kw.get("listed_from"):
        kw["listed_from"] = date.fromisoformat(str(kw["listed_from"]))
    if "notes" in kw:
        kw["notes"] = tuple(kw["notes"])
    kw["source"] = "user"
    base = T.BUILTIN_SPECS.get(root)
    return replace(base, **kw) if base else T.InstrumentSpec(**kw)


def _user_specs(store) -> dict[str, T.InstrumentSpec]:
    f = _user_file(store)
    if f is None or not f.exists():
        return {}
    raw = json.loads(f.read_text())
    return {k.upper(): _from_json(k.upper(), v) for k, v in raw.items()}


def all_specs(store=None) -> dict[str, T.InstrumentSpec]:
    return {**T.BUILTIN_SPECS, **T.SPOT_SPECS, **_user_specs(store)}


def get(root: str, store=None) -> T.InstrumentSpec:
    """The user's specification, else the built-in one, else the spot one; KeyError naming the known roots."""
    r = (root or "").upper()
    user = _user_specs(store)
    for table in (user, T.BUILTIN_SPECS, T.SPOT_SPECS):
        if r in table:
            return table[r]
    known = sorted({*T.BUILTIN_SPECS, *T.SPOT_SPECS, *user})
    raise KeyError(f"no specification for {root!r}: known roots are {', '.join(known)}")


def _validate(spec: T.InstrumentSpec) -> None:
    if not spec.root or not spec.root.isalnum() or not spec.root.isupper():
        raise ValueError(f"a root is upper-case letters and digits, not {spec.root!r}")
    if not spec.multiplier > 0:
        raise ValueError("the multiplier (dollars a point) must be above 0")
    if not spec.tick_size > 0:
        raise ValueError("the tick size must be above 0")
    bad = [m for m in spec.months if m not in T.MONTH_CODES]
    if bad:
        raise ValueError(f"unknown month codes {bad}: use {''.join(T.MONTH_CODES)}")
    if spec.asset_class not in T.ASSET_CLASSES:
        raise ValueError(f"asset class must be one of {T.ASSET_CLASSES}")


def save_user_spec(store, spec: T.InstrumentSpec) -> None:
    """Validate and write one specification into reference/futures/specs.json, under the store's write lock, atomically."""
    from strata.data.store import _atomic_text
    _validate(spec)
    f = _user_file(store)
    f.parent.mkdir(parents=True, exist_ok=True)
    with store._lock:
        cur = json.loads(f.read_text()) if f.exists() else {}
        d = asdict(spec)
        d.pop("root")
        d["listed_from"] = spec.listed_from.isoformat() if spec.listed_from else None
        d["notes"] = list(spec.notes)
        d["source"] = "user"
        cur[spec.root] = d
        _atomic_text(f, json.dumps(cur, indent=2, sort_keys=True))


def parse_series(series_id: str) -> dict:
    """{"root", "kind", "month", "year", "label"} of a series id; "NQ.b" is the built series. ValueError for anything else."""
    s = (series_id or "").strip()
    if s.endswith(".b") and T.SERIES_ID.match(s[:-2] + ".c"):
        return {"root": s[:-2], "kind": "built_continuous", "month": None, "year": None, "label": None}
    m = T.SERIES_ID.match(s)
    if not m:
        raise ValueError(f"{series_id!r} is not a series id: a dated contract (NQZ2026), a continuous series (NQ.c, NQ.c.label), NQ.b or BTC.spot")
    if m.group("month"):
        return {"root": m.group("root"), "kind": "contract", "month": T.MONTH_CODES[m.group("month")], "year": int(m.group("year")), "label": None}
    if s.endswith(".spot"):
        return {"root": m.group("root"), "kind": "spot", "month": None, "year": None, "label": None}
    return {"root": m.group("root"), "kind": "provider_continuous", "month": None, "year": None, "label": m.group("label")}


_CODE = {v: k for k, v in T.MONTH_CODES.items()}


def contract_id(root: str, year: int, month: int) -> str:
    return f"{root.upper()}{_CODE[month]}{year:04d}"


def from_two_digit(name: str, near: date) -> str:
    """("NQZ26", a date of its bars) -> "NQZ2026": the four-digit year nearest to `near` (also takes "NQZ6" with one digit)."""
    import re
    m = re.fullmatch(r"([A-Z0-9]+?)([FGHJKMNQUVXZ])(\d{1,2})", name.strip().upper())
    if not m:
        raise ValueError(f"{name!r} is not a contract name such as NQZ26")
    root, code, yy = m.group(1), m.group(2), m.group(3)
    mod = 10 ** len(yy)
    cands = [c for c in range(near.year - mod, near.year + mod + 1) if c % mod == int(yy)]
    year = min(cands, key=lambda y: (abs(y - near.year), -y))
    return f"{root}{code}{year:04d}"


def expiration_date(spec: T.InstrumentSpec, year: int, month: int) -> date:
    if spec.expiration != "third_friday":
        raise ValueError(f"{spec.root} has no expiration rule ({spec.expiration!r})")
    first = date(year, month, 1)
    return first + timedelta(days=(4 - first.weekday()) % 7 + 14)


def _months(spec: T.InstrumentSpec) -> list[int]:
    return sorted(T.MONTH_CODES[c] for c in spec.months)


def contracts_between(spec: T.InstrumentSpec, first: date, last: date) -> list[tuple[str, date]]:
    """(contract id, expiration) of every listed month whose front life (the trade date after the previous expiration through
    its own expiration) touches [first, last]."""
    out, ms = [], _months(spec)
    prev = None
    for y in range(first.year - 1, last.year + 2):
        for m in ms:
            exp = expiration_date(spec, y, m)
            if prev is not None and exp >= first and prev < last:
                out.append((contract_id(spec.root, y, m), exp))
            prev = exp
    return out


def _previous_expiration(spec: T.InstrumentSpec, year: int, month: int) -> date:
    ms = _months(spec)
    i = ms.index(month)
    py, pm = (year, ms[i - 1]) if i > 0 else (year - 1, ms[-1])
    return expiration_date(spec, py, pm)


def front_span(spec: T.InstrumentSpec, contract: str, rule: T.RollRule | None = None) -> tuple[date, date]:
    """First and last trade date on which `contract` is the front contract by the calendar rule: from (previous expiration -
    days) through the day before (own expiration - days). Calendar days; a date without bars simply has none."""
    rule = rule or T.RollRule()
    p = parse_series(contract)
    if p["kind"] != "contract":
        raise ValueError(f"{contract!r} is not a dated contract")
    exp = expiration_date(spec, p["year"], p["month"])
    prev = _previous_expiration(spec, p["year"], p["month"])
    return prev - timedelta(days=rule.days), exp - timedelta(days=rule.days + 1)


def round_to_tick(price: float, tick: float) -> float:
    """Nearest tick, halves away from zero, worked in decimal so 0.1 + 0.2 does not drift."""
    t = Decimal(str(tick))
    q = (Decimal(str(price)) / t).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    return float(q * t)


def asset_class(symbol: str, store=None) -> str:
    """future for a futures root or series id, crypto for a spot root, else the option side's SymbolMeta.kind."""
    s = (symbol or "").strip().upper()
    root = s
    try:
        p = parse_series(symbol.strip())
        root = p["root"]
        if p["kind"] == "spot":
            return "crypto"
    except ValueError:
        pass
    allspecs = all_specs(store)
    for r in (s, root):
        if r in allspecs:
            return allspecs[r].asset_class
    if store is None:
        from strata.data.store import MarketStore
        store = MarketStore()
    return store.symbol_meta(s).kind
