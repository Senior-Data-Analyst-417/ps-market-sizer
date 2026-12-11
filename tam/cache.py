"""Market library: the last 10 unique researched markets, shared by everyone using the app.

Stored as a JSON file next to the app. Entries older than CACHE_TTL_HOURS (default 24) are
treated as out of date, so the agent researches them again and picks up newly published data.
Note: free hosting resets local files when the app restarts, so the library starts empty again then.
"""
from __future__ import annotations

import json
import os
import re
import threading
from datetime import datetime, timezone
from pathlib import Path

CACHE_FILE = Path(os.environ.get("CACHE_FILE", Path(__file__).resolve().parent.parent / "data" / "cache" / "research_cache.json"))
MAX_ENTRIES = 10
_LOCK = threading.Lock()


def ttl_hours() -> float:
    try:
        from .ai import _setting
        return float(_setting("CACHE_TTL_HOURS") or 24)
    except Exception:
        return 24.0


def key_for(service: str, geography: str) -> str:
    norm = lambda s: re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()  # noqa: E731
    return f"{norm(service)}|{norm(geography)}"


def _read() -> list[dict]:
    try:
        return json.loads(CACHE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def _write(entries: list[dict]) -> None:
    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = CACHE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(entries, ensure_ascii=False), encoding="utf-8")
    tmp.replace(CACHE_FILE)


def age_hours(entry: dict) -> float:
    t = datetime.fromisoformat(entry["saved_at"])
    return (datetime.now(timezone.utc) - t).total_seconds() / 3600


def is_fresh(entry: dict) -> bool:
    return age_hours(entry) < ttl_hours()


def recent() -> list[dict]:
    with _LOCK:
        return sorted(_read(), key=lambda e: e["saved_at"], reverse=True)[:MAX_ENTRIES]


def find(service: str, geography: str) -> dict | None:
    k = key_for(service, geography)
    return next((e for e in recent() if e["key"] == k), None)


def save(service: str, geography: str, pack: dict, tam: float) -> dict:
    entry = {"key": key_for(service, geography), "service": service, "geography": geography,
             "saved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "tam": tam, "pack": pack}
    with _LOCK:
        entries = [e for e in _read() if e["key"] != entry["key"]]
        entries.insert(0, entry)
        _write(entries[:MAX_ENTRIES])
    return entry


def remove(key: str) -> None:
    with _LOCK:
        _write([e for e in _read() if e["key"] != key])
