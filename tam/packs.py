"""Load and validate market packs (one JSON file per service x geography)."""
from __future__ import annotations

import json
from pathlib import Path

from .engine import TYPES, flatten_inputs

PACK_DIR = Path(__file__).resolve().parent.parent / "data" / "packs"
REQUIRED = ("id", "service", "geography", "currency", "base_year", "shared", "segments", "topdown", "sam_som", "sources")


def validate(pack: dict) -> list[str]:
    """Return a list of problems; empty means the pack is usable."""
    errs = [f"missing field '{k}'" for k in REQUIRED if k not in pack]
    if errs:
        return errs
    src_ids = {s["id"] for s in pack["sources"]}
    for s in pack["sources"]:
        for k in ("id", "title", "url", "accessed"):
            if not s.get(k):
                errs.append(f"source {s.get('id', '?')} has no {k}")
    for path, d in flatten_inputs(pack).items():
        t = d.get("type")
        if t not in TYPES:
            errs.append(f"{path}: unknown type '{t}'")
        if t in ("sourced", "derived") and not d.get("source_id"):
            errs.append(f"{path}: {t} input needs a source_id")
        for sid in str(d.get("source_id") or "").split(","):
            if sid and sid.strip() not in src_ids:
                errs.append(f"{path}: source_id '{sid}' not in source list")
        if t != "missing" and d.get("value") is None:
            errs.append(f"{path}: value is empty but type is '{t}'")
        lo, v, hi = d.get("low"), d.get("value"), d.get("high")
        if None not in (lo, v, hi) and not (lo <= v <= hi):
            errs.append(f"{path}: expected low <= value <= high")
    return errs


def load_all(pack_dir: Path = PACK_DIR) -> dict[str, dict]:
    packs = {}
    for f in sorted(pack_dir.glob("*.json")):
        p = json.loads(f.read_text(encoding="utf-8"))
        problems = validate(p)
        if problems:
            raise ValueError(f"{f.name}: " + "; ".join(problems))
        packs[p["id"]] = p
    return packs


def catalogue(packs: dict[str, dict]) -> list[dict]:
    """Compact list used by the AI question parser and the dropdowns."""
    return [{"id": p["id"], "service": p["service"], "geography": p["geography"],
             "segments": [s["name"] for s in p["segments"]],
             "segment_ids": [s["id"] for s in p["segments"]], "base_year": p["base_year"]}
            for p in packs.values()]


def blank_pack(service: str, geography: str, base_year: int = 2025) -> dict:
    """Skeleton for a new market: every count missing, every rate an assumption."""
    def missing(label, unit):
        return {"label": label, "value": None, "low": None, "high": None, "unit": unit,
                "type": "missing", "source_id": None, "note": "Missing: add a sourced value."}

    def assume(label, v, lo, hi, unit="share"):
        return {"label": label, "value": v, "low": lo, "high": hi, "unit": unit,
                "type": "assumption", "source_id": None, "note": "Assumption: placeholder, review."}

    slug = f"{service[:20]}-{geography[:10]}".lower().replace(" ", "-")
    return {
        "id": slug, "service": service, "service_definition": "", "geography": geography,
        "currency": "USD", "base_year": base_year, "units": "USD per year",
        "pack_status": "Draft: created in the app, nothing sourced yet",
        "shared": {"onshore_wage": missing("Annual cost of the work done in-house", "USD per year"),
                   "offshore_price_ratio": assume("Outsourced price as % of in-house cost", 0.4, 0.25, 0.6)},
        "segments": [], "topdown": {"analyst_jobs": missing("Workers doing this job", "jobs"),
                                    "target_industry_share": assume("Share in target industries", 0.5, 0.3, 0.7),
                                    "outsourceable_share": assume("Share of work outsourceable", 0.05, 0.02, 0.1)},
        "sam_som": {"serviceable_share": assume("SAM share", 0.6, 0.4, 0.8),
                    "obtainable_share": assume("SOM share", 0.05, 0.02, 0.1)},
        "known_issues": ["Draft pack: all counts are missing until sourced."], "sources": [],
    }
