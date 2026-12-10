"""Offline alerts report latest cached modal prices, not historical spikes."""

import pytest
from mandi_price_tracker.cli import main
from mandi_price_tracker.db import MandiStore


def record(market, date, price, commodity="Onion", variety="Local"):
    return {"state": "Example", "district": "District", "market": market, "commodity": commodity,
            "variety": variety, "arrival_date": date, "min_price": price, "modal_price": price, "max_price": price}


def test_alert_uses_latest_price_per_market_and_variety(tmp_path, capsys):
    db_path = tmp_path / "prices.sqlite"
    store = MandiStore(db_path)
    store.upsert_records([
        record("Falling", "2026-12-01", 4000), record("Falling", "2026-12-02", 2000),
        record("Rising", "2026-12-01", 2000), record("Rising", "2026-12-02", 3000),
        record("Rising", "2026-12-02", 3500, variety="Other"),
        record("Equal", "2026-12-02", 2500), record("Potato market", "2026-12-02", 9000, commodity="Potato"),
    ])
    store.close()
    assert main(["--db", str(db_path), "alert", "--commodity", "onion", "--above", "2500"]) == 0
    output = capsys.readouterr().out
    assert "Rising Onion (Local): 3000 > 2500 INR/quintal" in output
    assert "Rising Onion (Other): 3500 > 2500 INR/quintal" in output
    assert "Falling" not in output and "Equal" not in output and "Potato market" not in output
    assert "2026-12-02" in output and "2026-12-01" not in output


@pytest.mark.parametrize("threshold", ["2500", "0"])
def test_alert_empty_cache(tmp_path, capsys, threshold):
    assert main(["--db", str(tmp_path / "empty.sqlite"), "alert", "--commodity", "Onion", "--above", threshold]) == 0
    assert "No cached modal prices above" in capsys.readouterr().out


@pytest.mark.parametrize("threshold", ["nan", "inf", "-1", "not-a-price"])
def test_alert_rejects_invalid_threshold_before_opening_db(tmp_path, capsys, threshold):
    db_path = tmp_path / "unused.sqlite"
    with pytest.raises(SystemExit) as error:
        main(["--db", str(db_path), "alert", "--commodity", "Onion", "--above", threshold])
    assert error.value.code == 2
    assert "finite non-negative price" in capsys.readouterr().err
    assert not db_path.exists()


def test_alert_does_not_truncate_to_dashboard_limit(tmp_path, capsys):
    db_path = tmp_path / "prices.sqlite"
    store = MandiStore(db_path)
    store.upsert_records([record("Market", "2026-12-01", 3000, variety=f"Variety {i}") for i in range(205)])
    store.close()
    assert main(["--db", str(db_path), "alert", "--commodity", "Onion", "--above", "2500"]) == 0
    assert capsys.readouterr().out.count(" > 2500 INR/quintal") == 205


@pytest.mark.parametrize("commodity", ["", "   "])
def test_alert_requires_nonempty_commodity(tmp_path, capsys, commodity):
    db_path = tmp_path / "unused.sqlite"
    with pytest.raises(SystemExit) as error:
        main(["--db", str(db_path), "alert", "--commodity", commodity, "--above", "2500"])
    assert error.value.code == 2
    assert "commodity must not be empty" in capsys.readouterr().err
    assert not db_path.exists()
