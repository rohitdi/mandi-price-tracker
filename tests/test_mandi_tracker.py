"""Tests for mandi-price-tracker (mocked data.gov.in API, zero live network)."""

import csv
import io
from pathlib import Path
from unittest.mock import MagicMock
from fastapi.testclient import TestClient
import requests

from mandi_price_tracker.db import MandiStore
from mandi_price_tracker.fetcher import fetch_and_store, seed_sample_data
from mandi_price_tracker.web import create_app

SAMPLE_JSON = Path(__file__).resolve().parent.parent / "examples" / "sample_mandi_prices.json"


def test_seed_search_and_trend_history(tmp_path: Path):
    store = MandiStore(tmp_path / "mandi.sqlite")
    try:
        assert seed_sample_data(store, SAMPLE_JSON) == 8
        # Re-seeding upserts without creating duplicate rows
        seed_sample_data(store, SAMPLE_JSON)
        belagavi_onions = store.search_prices(state="Karnataka", district="Belagavi", commodity="Onion")
        assert len(belagavi_onions) == 3

        trend = store.get_trend("Onion", market="Belagavi")
        assert [p["arrival_date"] for p in trend] == ["2026-12-01", "2026-12-03", "2026-12-05"]
        assert [p["modal_price"] for p in trend] == [2200.0, 2400.0, 2600.0]
    finally:
        store.close()


def test_fetch_ttl_cache_and_graceful_api_down_errors(tmp_path: Path):
    store = MandiStore(tmp_path / "mandi.sqlite")
    try:
        # Missing API key returns clear message without crashing
        res_missing = fetch_and_store(store, api_key="")
        assert res_missing["status"] == "missing_key"

        # Mocked successful fetch
        sess = MagicMock()
        ok = MagicMock(status_code=200)
        ok.json.return_value = {
            "records": [
                {
                    "state": "Karnataka",
                    "district": "Belagavi",
                    "market": "Belagavi",
                    "commodity": "Potato",
                    "variety": "Local",
                    "arrival_date": "06/12/2026",
                    "min_price": "1500",
                    "max_price": "2100",
                    "modal_price": "1800",
                }
            ]
        }
        sess.get.return_value = ok
        now = [1000.0]
        res_ok = fetch_and_store(store, api_key="secret-api-key", session=sess, now_fn=lambda: now[0])
        assert res_ok["status"] == "ok"
        assert res_ok["count"] == 1

        # Second call within TTL hits cache without calling API
        now[0] += 600.0
        res_cached = fetch_and_store(store, api_key="secret-api-key", ttl_minutes=60, session=sess, now_fn=lambda: now[0])
        assert res_cached["status"] == "cached"
        assert sess.get.call_count == 1

        # API outage returns clear api_down status and never exposes key
        sess.get.side_effect = requests.ConnectionError("Connection refused")
        res_down = fetch_and_store(store, api_key="secret-api-key", force=True, session=sess, now_fn=lambda: now[0])
        assert res_down["status"] == "api_down"
        assert "secret-api-key" not in res_down["message"]
    finally:
        store.close()


def test_fastapi_endpoints_with_auto_seeded_sample(tmp_path: Path):
    app = create_app(tmp_path / "web.sqlite", sample_path=SAMPLE_JSON)
    client = TestClient(app)

    r_prices = client.get("/api/prices", params={"district": "Belagavi", "commodity": "Onion"})
    assert r_prices.status_code == 200
    assert len(r_prices.json()["records"]) == 3

    r_trend = client.get("/api/trend", params={"commodity": "Onion", "market": "Belagavi"})
    assert r_trend.status_code == 200
    assert len(r_trend.json()["points"]) == 3

    r_sync = client.post("/api/sync")
    assert r_sync.status_code == 200
    assert r_sync.json()["status"] == "missing_key"

def test_filtered_csv_matches_search_results(tmp_path: Path):
    client = TestClient(create_app(tmp_path / "csv.sqlite", sample_path=SAMPLE_JSON))
    filters = {"district": "Belagavi", "commodity": "Onion"}
    expected = client.get("/api/prices", params=filters).json()["records"]
    response = client.get("/api/prices.csv", params=filters)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["content-disposition"] == 'attachment; filename="mandi-prices.csv"'
    rows = list(csv.DictReader(io.StringIO(response.text)))
    assert len(rows) == 3
    assert rows == [{key: str(value) for key, value in row.items()} for row in expected]

    empty = client.get("/api/prices.csv", params={"market": "unknown market"})
    reader = csv.DictReader(io.StringIO(empty.text))
    assert reader.fieldnames == list(rows[0])
    assert list(reader) == []


def test_price_filter_suggestions(tmp_path: Path):
    client = TestClient(create_app(tmp_path / "web.sqlite", sample_path=SAMPLE_JSON))
    page = client.get("/").text
    filters = client.get("/api/prices").json()["filters"]
    for field in ("state", "district", "market", "commodity"):
        assert filters[field + "s"]
        assert f'<input id="{field}" list="{field}-options"' in page
        assert f'<datalist id="{field}-options">' in page
