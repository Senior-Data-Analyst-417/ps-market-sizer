"""TAM calculation engine.

Pure Python, no AI and no UI. Every number the app shows comes from here, so any
result can be reproduced by calling these functions (or by opening the Excel export,
which repeats the same formulas).

Method A (bottom-up):
    TAM = sum over segments of  firms x need_share x FTE_per_firm x price_per_FTE
    price_per_FTE = onshore_wage x offshore_price_ratio

Method B (top-down labour pool, cross-check):
    TAM = analyst_jobs x target_industry_share x outsourceable_share x price_per_FTE

SAM = TAM x serviceable_share ;  SOM = SAM x obtainable_share
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field

TYPES = ("sourced", "derived", "proxy", "assumption", "missing", "override")
SCENARIOS = ("low", "base", "high")


# --------------------------------------------------------------------------- inputs
def flatten_inputs(pack: dict) -> dict[str, dict]:
    """Return {path: input_definition} for every input in a pack.

    Paths: shared.<key>, seg.<segment_id>.<key>, td.<key>, ss.<key>
    """
    out: dict[str, dict] = {}
    for k, v in pack.get("shared", {}).items():
        out[f"shared.{k}"] = v
    for seg in pack.get("segments", []):
        for k in ("count", "need_share", "fte_per_firm"):
            out[f"seg.{seg['id']}.{k}"] = seg[k]
    for k, v in pack.get("topdown", {}).items():
        out[f"td.{k}"] = v
    for k, v in pack.get("sam_som", {}).items():
        out[f"ss.{k}"] = v
    return out


def resolve(pack: dict, overrides: dict | None = None, scenario: str = "base",
            only: str | None = None) -> dict[str, float | None]:
    """Value for every input path under a scenario.

    scenario 'base' uses `value`; 'low'/'high' use those fields.
    `only` (a path) applies the scenario to that one input and base to the rest
    (used for the tornado chart). User overrides always replace the base value;
    for low/high scenarios an overridden input keeps the user's value.
    """
    overrides = overrides or {}
    vals: dict[str, float | None] = {}
    for path, d in flatten_inputs(pack).items():
        use = scenario if (only is None or only == path) else "base"
        if path in overrides and overrides[path] is not None:
            vals[path] = float(overrides[path])
            if use != "base" and only == path:
                # tornado on an overridden input: still swing to the pack low/high
                key = "low" if use == "low" else "high"
                vals[path] = _num(d.get(key))
            continue
        key = "value" if use == "base" else use
        vals[path] = _num(d.get(key))
    return vals


def _num(x):
    if x is None or x == "":
        return None
    return float(x)


# --------------------------------------------------------------------------- results
@dataclass
class SegmentResult:
    id: str
    name: str
    firms: float | None
    need_share: float | None
    fte_per_firm: float | None
    price_per_fte: float | None
    addressable_firms: float
    ftes: float
    tam: float
    missing: list[str] = field(default_factory=list)


def price_per_fte(vals: dict) -> float | None:
    """Price of one unit. Packs either give it directly (shared.unit_price) or as wage x ratio."""
    if "shared.unit_price" in vals:
        return vals["shared.unit_price"]
    w, r = vals.get("shared.onshore_wage"), vals.get("shared.offshore_price_ratio")
    if w is None or r is None:
        return None
    return w * r


def bottom_up(pack: dict, vals: dict) -> dict:
    p = price_per_fte(vals)
    rows: list[SegmentResult] = []
    for seg in pack["segments"]:
        sid = seg["id"]
        f = vals.get(f"seg.{sid}.count")
        n = vals.get(f"seg.{sid}.need_share")
        e = vals.get(f"seg.{sid}.fte_per_firm")
        missing = [k for k, v in (("count", f), ("need_share", n), ("fte_per_firm", e), ("price_per_fte", p)) if v is None]
        if missing:
            rows.append(SegmentResult(sid, seg["name"], f, n, e, p, 0.0, 0.0, 0.0, missing))
            continue
        addressable = f * n
        ftes = addressable * e
        rows.append(SegmentResult(sid, seg["name"], f, n, e, p, addressable, ftes, ftes * p))
    total = sum(r.tam for r in rows)
    return {"segments": rows, "price_per_fte": p, "tam": total,
            "ftes": sum(r.ftes for r in rows),
            "missing_segments": [r.name for r in rows if r.missing]}


def top_down(vals: dict) -> dict:
    p = price_per_fte(vals)
    j = vals.get("td.analyst_jobs")
    s = vals.get("td.target_industry_share")
    o = vals.get("td.outsourceable_share")
    if None in (p, j, s, o):
        return {"available": False, "tam": None, "ftes": None,
                "missing": [k for k, v in (("analyst_jobs", j), ("target_industry_share", s),
                                           ("outsourceable_share", o), ("price_per_fte", p)) if v is None]}
    ftes = j * s * o
    return {"available": True, "tam": ftes * p, "ftes": ftes, "missing": []}


def sam_som(vals: dict, tam: float) -> dict:
    s = vals.get("ss.serviceable_share") or 0.0
    o = vals.get("ss.obtainable_share") or 0.0
    sam = tam * s
    return {"tam": tam, "sam": sam, "som": sam * o, "serviceable_share": s, "obtainable_share": o}


def run(pack: dict, overrides: dict | None = None, scenario: str = "base") -> dict:
    """Full model run for one scenario."""
    vals = resolve(pack, overrides, scenario)
    bu = bottom_up(pack, vals)
    td = top_down(vals)
    gap = None
    if td["available"] and bu["tam"]:
        gap = (td["tam"] - bu["tam"]) / bu["tam"]
    return {"scenario": scenario, "values": vals, "bottom_up": bu, "top_down": td,
            "sam_som": sam_som(vals, bu["tam"]), "method_gap": gap}


def scenarios(pack: dict, overrides: dict | None = None) -> dict[str, float]:
    return {s: run(pack, overrides, s)["bottom_up"]["tam"] for s in SCENARIOS}


def monte_carlo(pack: dict, overrides: dict | None = None, n: int = 3000, seed: int = 7) -> dict:
    """Realistic range: draw every uncertain input from a triangular(low, base, high).

    Fixed seed, so the same inputs always give the same P10/P50/P90.
    Overridden inputs are held at the user's value.
    """
    import random
    rng = random.Random(seed)
    base = resolve(pack, overrides)
    defs = flatten_inputs(pack)
    uncertain = []
    for path, d in defs.items():
        if path.startswith(("td.", "ss.")) or (overrides and path in overrides):
            continue
        lo, hi, mid = _num(d.get("low")), _num(d.get("high")), base.get(path)
        if None not in (lo, hi, mid) and lo < hi:
            uncertain.append((path, lo, hi, mid))
    draws = []
    for _ in range(n):
        vals = dict(base)
        for path, lo, hi, mid in uncertain:
            vals[path] = rng.triangular(lo, hi, mid)
        draws.append(bottom_up(pack, vals)["tam"])
    draws.sort()

    def pct(q):
        return draws[min(n - 1, int(q * n))]
    return {"p10": pct(0.10), "p50": pct(0.50), "p90": pct(0.90), "n": n, "seed": seed,
            "draws": draws, "uncertain_inputs": len(uncertain)}


def tornado(pack: dict, overrides: dict | None = None) -> list[dict]:
    """Swing of bottom-up TAM when each input moves to its low/high, others at base."""
    base = run(pack, overrides)["bottom_up"]["tam"]
    defs = flatten_inputs(pack)
    out = []
    for path, d in defs.items():
        if path.startswith(("td.", "ss.")):
            continue  # do not affect the bottom-up TAM
        lo, hi = _num(d.get("low")), _num(d.get("high"))
        if lo is None or hi is None or lo == hi:
            continue
        t_lo = bottom_up(pack, resolve(pack, overrides, "low", only=path))["tam"]
        t_hi = bottom_up(pack, resolve(pack, overrides, "high", only=path))["tam"]
        out.append({"path": path, "label": label_for(pack, path), "type": d.get("type"),
                    "low_value": lo, "high_value": hi, "tam_low": t_lo, "tam_high": t_hi,
                    "swing": abs(t_hi - t_lo), "base": base})
    out.sort(key=lambda r: r["swing"], reverse=True)
    return out


# --------------------------------------------------------------------------- quality
def label_for(pack: dict, path: str) -> str:
    d = flatten_inputs(pack)[path]
    if path.startswith("seg."):
        sid = path.split(".")[1]
        name = next(s["name"] for s in pack["segments"] if s["id"] == sid)
        unit, buyer = pack.get("unit_name"), pack.get("buyer_name")
        if unit:  # researched / generic markets
            short = {"count": f"number of {buyer or 'buyers'}", "need_share": "share that buys",
                     "fte_per_firm": f"{unit} per buyer per year"}[path.split(".")[2]]
        else:
            short = {"count": "firms", "need_share": "need share", "fte_per_firm": "FTE per firm"}[path.split(".")[2]]
        return f"{name}: {short}"
    return d.get("label", path)


def effective_type(pack: dict, path: str, overrides: dict | None) -> str:
    if overrides and path in overrides and overrides[path] is not None:
        return "override"
    return flatten_inputs(pack)[path].get("type", "assumption")


def flags(pack: dict, overrides: dict | None = None, today_year: int = 2026) -> list[dict]:
    """Missing data, stale sources and uncertainty warnings, most severe first."""
    out: list[dict] = []
    defs = flatten_inputs(pack)
    vals = resolve(pack, overrides)
    for path, d in defs.items():
        if vals.get(path) is None:
            out.append({"level": "missing", "path": path, "text": f"Missing: {label_for(pack, path)}. {d.get('note', '')}".strip()})
    src_by_id = {s["id"]: s for s in pack.get("sources", [])}
    for s in pack.get("sources", []):
        yr = str(s.get("published", ""))[:4]
        if yr.isdigit() and today_year - int(yr) >= 3:
            out.append({"level": "stale", "path": None, "text": f"Stale source {s['id']} ({s['publisher']}, {yr}): refresh before relying on it."})
    for path, d in defs.items():
        if d.get("type") == "proxy" and not (overrides and path in overrides):
            out.append({"level": "proxy", "path": path, "text": f"Proxy used: {label_for(pack, path)}. {d.get('note', '')}".strip()})
    ceil = pack.get("spend_ceiling")
    if ceil and ceil.get("value"):
        tam = bottom_up(pack, vals)["tam"]
        share = tam / ceil["value"]
        if share > 0.03:
            out.append({"level": "check", "path": None,
                        "text": f"Sense check: this TAM is {share:.1%} of all household spending in {pack['geography']} "
                                f"(${ceil['value'] / 1e9:,.0f}B, World Bank). That is very high for one product: check the "
                                "share that buys, the amount per buyer and the price."})
    for issue in pack.get("known_issues", []):
        out.append({"level": "caveat", "path": None, "text": issue})
    order = {"missing": 0, "check": 1, "stale": 2, "proxy": 3, "caveat": 4}
    out.sort(key=lambda f: order[f["level"]])
    _ = src_by_id
    return out


def confidence(pack: dict, overrides: dict | None = None) -> dict:
    """Share of inputs by evidence type, and a simple confidence grade.

    Grade looks at the inputs that drive the bottom-up TAM: counts and price.
    """
    defs = flatten_inputs(pack)
    counts = {t: 0 for t in TYPES}
    for path in defs:
        counts[effective_type(pack, path, overrides)] += 1
    total = sum(counts.values()) or 1
    evidence = (counts["sourced"] + counts["derived"]) / total
    missing = counts["missing"]
    grade = "High" if evidence >= 0.5 and not missing else "Medium" if evidence >= 0.25 and missing <= 1 else "Low"
    return {"counts": counts, "evidence_share": evidence, "grade": grade}


def trace(pack: dict, result: dict) -> list[str]:
    """Human-readable arithmetic, one line per step, for the audit tab."""
    v = result["values"]
    bu = result["bottom_up"]
    lines = []
    p = bu["price_per_fte"]
    unit = pack.get("unit_name", "FTE")
    buyer = pack.get("buyer_name", "firms")
    if p is not None and "shared.unit_price" in v:
        lines.append(f"Price per {unit} = {p:,.2f} {pack['currency']} (direct input)")
    elif p is not None:
        lines.append(f"Price per FTE = {v['shared.onshore_wage']:,.0f} x {v['shared.offshore_price_ratio']:.0%} = {p:,.0f} {pack['currency']}")
    for r in bu["segments"]:
        if r.missing:
            lines.append(f"{r.name}: not calculated, missing {', '.join(r.missing)}")
        else:
            lines.append(f"{r.name}: {r.firms:,.0f} {buyer} x {r.need_share:.0%} buy x {r.fte_per_firm:g} {unit} x {p:,.2f} = {r.tam:,.0f}")
    lines.append(f"Bottom-up TAM = {bu['tam']:,.0f} {pack['currency']} per year")
    td = result["top_down"]
    if td["available"]:
        lines.append(f"Top-down TAM = {v['td.analyst_jobs']:,.0f} jobs x {v['td.target_industry_share']:.0%} x {v['td.outsourceable_share']:.0%} x {p:,.0f} = {td['tam']:,.0f}")
    else:
        lines.append("Top-down TAM: not available, missing " + ", ".join(td["missing"]))
    ss = result["sam_som"]
    lines.append(f"SAM = {ss['tam']:,.0f} x {ss['serviceable_share']:.0%} = {ss['sam']:,.0f};  SOM = SAM x {ss['obtainable_share']:.0%} = {ss['som']:,.0f}")
    return lines


def apply_overrides_to_pack(pack: dict, overrides: dict) -> dict:
    """Copy of the pack with overrides written in as values (type 'override')."""
    p = deepcopy(pack)
    defs = flatten_inputs(p)
    for path, val in (overrides or {}).items():
        if path in defs and val is not None:
            # low/high = the override too, matching run(): an overridden input is held fixed
            defs[path].update(value=float(val), low=float(val), high=float(val), type="override")
    return p
