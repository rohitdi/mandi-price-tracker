"""CSV downloads use the same search filters without truncating history."""

import csv
import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from mandi_price_tracker.db import MandiStore
from mandi_price_tracker.web import create_app

SAMPLE = Path(__file__).resolve().parent.parent / "examples/sample_mandi_prices.json"
FIELDS = ["arrival_date", "state", "district", "market", "commodity", "variety", "min_price", "modal_price", "max_price"]


@pytest.mark.parametrize("filters", [
    {}, {"state": "Karnataka"}, {"district": "Belagavi"}, {"market": "Hubli"},
    {"commodity": "Onion"}, {"state": "karnataka", "district": "Belagavi", "market": "Belagavi", "commodity": "Onion"},
    {"commodity": "Not in sample"},
])
def test_csv_matches_filtered_prices(tmp_path, filters):
    with TestClient(create_app(tmp_path / "prices.sqlite", sample_path=SAMPLE)) as client:
        response = client.get("/api/prices.csv", params=filters)
        assert response.status_code == 200
        assert response.headers["content-type"] == "text/csv; charset=utf-8"
        assert response.headers["content-disposition"] == 'attachment; filename="mandi-prices.csv"'
        reader = csv.DictReader(io.StringIO(response.text, newline=""))
        assert reader.fieldnames == FIELDS
        expected = client.get("/api/prices", params=filters).json()["records"]
        assert list(reader) == [{key: str(record[key]) for key in FIELDS} for record in expected]


def test_csv_quotes_text_and_exports_beyond_dashboard_limit(tmp_path):
    db_path = tmp_path / "prices.sqlite"
    store = MandiStore(db_path)
    market = 'Market, "North"\nक्षेत्र'
    records = [{"state": "Example", "district": "District", "market": market, "commodity": "Onion",
                "variety": f"Variety {i}", "arrival_date": "2026-12-01", "min_price": 100,
                "modal_price": 150, "max_price": 200} for i in range(205)]
    store.upsert_records(records)
    store.close()
    with TestClient(create_app(db_path)) as client:
        response = client.get("/api/prices.csv", params={"market": market})
        assert response.status_code == 200
        rows = list(csv.DictReader(io.StringIO(response.text, newline="")))
        assert len(rows) == 205
        assert {row["variety"] for row in rows} == {record["variety"] for record in records}
        assert all(row["market"] == market for row in rows)
