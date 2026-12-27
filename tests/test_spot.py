import datetime as dt
import json

import pytest

from sahkosopimusneuvoja import config
from sahkosopimusneuvoja.sources import spot


def test_vat_factor_follows_the_rate_history():
    assert config.vat_factor(dt.date(2022, 11, 30)) == pytest.approx(1.24)
    assert config.vat_factor(dt.date(2022, 12, 1)) == pytest.approx(1.10)
    assert config.vat_factor(dt.date(2023, 4, 30)) == pytest.approx(1.10)
    assert config.vat_factor(dt.date(2023, 5, 1)) == pytest.approx(1.24)
    assert config.vat_factor(dt.date(2024, 8, 31)) == pytest.approx(1.24)
    assert config.vat_factor(dt.date(2024, 9, 1)) == pytest.approx(1.255)


def test_eur_mwh_to_c_kwh():
    # 100 EUR/MWh = 10 c/kWh verottomana
    assert config.eur_mwh_to_c_kwh(100.0, dt.date(2023, 1, 1)) == pytest.approx(11.00)
    assert config.eur_mwh_to_c_kwh(100.0, dt.date(2022, 1, 1)) == pytest.approx(12.40)
    assert config.eur_mwh_to_c_kwh(100.0, dt.date(2024, 1, 1)) == pytest.approx(12.40)
    assert config.eur_mwh_to_c_kwh(100.0, dt.date(2025, 1, 1)) == pytest.approx(12.55)


def elering_json(rows):
    return json.dumps({"data": {"fi": rows}})


def test_fetch_prices_converts_utc_to_local_and_adds_vat(monkeypatch):
    # 2024-08-31T22:00Z = 1.9.2024 00:00 suomen aikaa -> uusi ALV (25,5 %)
    rows = [
        {"timestamp": int(dt.datetime(2024, 8, 31, 21, tzinfo=dt.timezone.utc).timestamp()), "price": 40.0},
        {"timestamp": int(dt.datetime(2024, 8, 31, 22, tzinfo=dt.timezone.utc).timestamp()), "price": 100.0},
    ]
    monkeypatch.setattr(spot, "http_get", lambda url, timeout=0: elering_json(rows))
    prices = spot.fetch_prices(dt.date(2024, 8, 31), dt.date(2024, 9, 2))
    assert prices[("2024-08-31", 23, 0)] == pytest.approx(40.0 / 10 * 1.24)   # vielä 24 %
    assert prices[("2024-09-01", 0, 0)] == pytest.approx(100.0 / 10 * 1.255)  # jo 25,5 %


def test_fetch_prices_chunks_by_year(monkeypatch):
    calls = []

    def fake(url, timeout=0):
        calls.append(url)
        return elering_json([{"timestamp": 1735689600, "price": 50.0}])   # 1.1.2025 00:00 UTC

    monkeypatch.setattr(spot, "http_get", fake)
    spot.fetch_prices(dt.date(2024, 1, 1), dt.date(2026, 1, 1))
    assert len(calls) == 3

    monkeypatch.setattr(spot, "http_get", lambda url, timeout=0: elering_json([]))
    with pytest.raises(spot.SpotError):
        spot.fetch_prices(dt.date(2025, 1, 1), dt.date(2025, 2, 1))


def test_hourly_averages_quarter_hours():
    prices = {
        ("2025-10-01", 10, 0): 4.0,
        ("2025-10-01", 10, 15): 6.0,
        ("2025-10-01", 10, 30): 8.0,
        ("2025-10-01", 10, 45): 10.0,
        ("2025-10-01", 11, 0): 3.0,
    }
    hourly = spot.hourly(prices)
    assert hourly[("2025-10-01", 10)] == pytest.approx(7.0)
    assert hourly[("2025-10-01", 11)] == pytest.approx(3.0)
    assert spot.monthly_means(prices)["2025-10"] == pytest.approx(6.2)


def test_cache_stores_vat_free_eur_mwh_and_loads_as_c_kwh(tmp_path):
    raw = {("2025-01-01", 0, 0): 50.0, ("2025-01-01", 0, 15): 60.0}
    spot.save_cache(raw)
    assert spot.load_cache() == pytest.approx({key: value / 10 * 1.255 for key, value in raw.items()})
    assert spot.load_cache(tmp_path / "olematon.csv") == {}


def test_refresh_merges_fetched_into_cache(monkeypatch):
    spot.save_cache({("2025-01-01", 0, 0): 50.0})

    def fake(url, timeout=0):
        return elering_json([{"timestamp": 1735776000, "price": 80.0}])   # 2.1.2025 00:00 UTC

    monkeypatch.setattr(spot, "http_get", fake)
    merged, warning = spot.refresh(dt.date(2025, 1, 2), dt.date(2025, 1, 3))
    assert warning is None
    assert ("2025-01-01", 0, 0) in merged and ("2025-01-02", 2, 0) in merged


def test_refresh_falls_back_to_cache(monkeypatch):
    spot.save_cache({("2025-01-01", 0, 0): 50.0})

    def broken(url, timeout=0):
        raise RuntimeError("verkko poikki")

    monkeypatch.setattr(spot, "http_get", broken)
    cached, warning = spot.refresh(dt.date(2025, 1, 2), dt.date(2025, 1, 3))
    assert cached == pytest.approx({("2025-01-01", 0, 0): 50.0 / 10 * 1.255})
    assert "välimuistia" in warning
