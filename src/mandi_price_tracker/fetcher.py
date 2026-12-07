"""Official data.gov.in Agmarknet API client, TTL cache, and sample seeder."""

from datetime import datetime
import json
from pathlib import Path
import time
import requests

from .db import MandiStore

DEFAULT_RESOURCE_ID = "9ef84268-d588-465a-a308-a864a43d0070"


def _normalize_date(raw: str) -> str:
    s = raw.strip()
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(s, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return s


def normalize_record(raw: dict) -> dict:
    """Normalize data.gov.in Agmarknet JSON fields to our internal schema."""
    return {
        "state": str(raw.get("state", "")).strip(),
        "district": str(raw.get("district", "")).strip(),
        "market": str(raw.get("market", "")).strip(),
        "commodity": str(raw.get("commodity", "")).strip(),
        "variety": str(raw.get("variety", "")).strip(),
        "arrival_date": _normalize_date(str(raw.get("arrival_date", ""))),
        "min_price": float(raw.get("min_price") or 0),
        "max_price": float(raw.get("max_price") or 0),
        "modal_price": float(raw.get("modal_price") or 0),
    }


def seed_sample_data(store: MandiStore, sample_path: Path) -> int:
    if not sample_path.is_file():
        raise FileNotFoundError(f"Sample data not found: {sample_path}")
    raw = json.loads(sample_path.read_text(encoding="utf-8"))
    records = [normalize_record(r) for r in raw]
    return store.upsert_records(records)


def fetch_and_store(
    store: MandiStore,
    api_key: str,
    resource_id: str = DEFAULT_RESOURCE_ID,
    state: str = "",
    ttl_minutes: float = 60.0,
    force: bool = False,
    session: requests.Session | None = None,
    now_fn=time.time,
) -> dict:
    """Fetch Agmarknet daily prices from data.gov.in with TTL caching and clear error statuses."""
    now = now_fn()
    cache_key = f"agmarknet:{state.lower() or 'all'}"
    last = store.get_last_sync(cache_key)
    if not force and last and last["status"] == "ok":
        age_min = (now - last["fetched_at"]) / 60.0
        if age_min < ttl_minutes:
            return {"status": "cached", "count": 0, "message": f"Using cached data ({age_min:.1f}m old)."}

    if not api_key.strip():
        msg = "DATA_GOV_API_KEY is not configured. Showing locally cached/sample data."
        return {"status": "missing_key", "count": 0, "message": msg}

    url = f"https://api.data.gov.in/resource/{resource_id.strip() or DEFAULT_RESOURCE_ID}"
    params: dict[str, object] = {
        "api-key": api_key.strip(),
        "format": "json",
        "limit": 500,
    }
    if state.strip():
        params["filters[state]"] = state.strip()

    sess = session or requests.Session()
    try:
        resp = sess.get(url, params=params, timeout=15)
    except requests.RequestException as exc:
        msg = f"data.gov.in API unreachable ({type(exc).__name__}). Showing cached data."
        store.set_last_sync("api_down", msg, now, key=cache_key)
        return {"status": "api_down", "count": 0, "message": msg}

    if resp.status_code != 200:
        msg = f"data.gov.in returned HTTP {resp.status_code}. Showing cached data."
        store.set_last_sync("http_error", msg, now, key=cache_key)
        return {"status": "http_error", "count": 0, "message": msg}

    try:
        data = resp.json()
        raw_records = data.get("records", [])
        normalized = [normalize_record(r) for r in raw_records if r.get("commodity")]
        count = store.upsert_records(normalized)
        msg = f"Synced {count} record(s) from data.gov.in."
        store.set_last_sync("ok", msg, now, key=cache_key)
        return {"status": "ok", "count": count, "message": msg}
    except (ValueError, TypeError) as exc:
        msg = f"Unexpected response from data.gov.in: {exc}"
        store.set_last_sync("parse_error", msg, now, key=cache_key)
        return {"status": "parse_error", "count": 0, "message": msg}
