import datetime as dt

import pytest

from sahkosopimusneuvoja import report
from sahkosopimusneuvoja.sources import oomi, spot
from sahkosopimusneuvoja.sources.oomi import Offer


@pytest.fixture
def kiinteat_hinnat(monkeypatch, tasahinnat):
    """Ei verkkoa: spot.ensure palauttaa annetut hinnat ja varoituksen."""
    kutsut = []

    def fake_ensure(start, end, path=None):
        kutsut.append((start, end))
        return tasahinnat, None

    monkeypatch.setattr(spot, "ensure", fake_ensure)
    return kutsut


def test_run_returns_period_profile_and_offers(kahden_kuukauden_csv, kiinteat_hinnat):
    offers = [
        Offer("Pörssi", "spot", 0.50, "c/kWh", base_fee=4.0, fetched=None),
        Offer("Jousto", "hybridi", 9.00, "c/kWh", base_fee=5.0, free_months=1),
    ]
    tulos = report.run(kahden_kuukauden_csv, "2025-01", "2025-02", offers=offers)

    assert tulos["period"] == {"start": "2025-01", "end": "2025-02", "months": 2, "kwh": 1416.0}
    assert tulos["profile"]["annual_kwh"] == pytest.approx(1416.0)   # kuukausikeskiarvojen summa
    assert [r["month"] for r in tulos["profile"]["shares"]] == [1, 2]
    assert tulos["profile"]["shares"][0]["share"] == pytest.approx(744.0 / 1416.0, abs=1e-4)
    assert tulos["profile"]["shares"][0]["kwh"] == pytest.approx(744.0)      # 31 × 24 h
    assert tulos["profile"]["shares"][1]["kwh"] == pytest.approx(672.0)      # 28 × 24 h
    assert sum(r["share"] for r in tulos["profile"]["shares"]) == pytest.approx(1.0, abs=1e-4)
    assert len(tulos["profile"]["hourly"]) == 24
    assert tulos["profile"]["hourly"][0] == pytest.approx(1.0)               # 1 kWh joka tunti

    assert tulos["kulutusvaikutus"]["c_kwh"] == pytest.approx(0.0)
    assert tulos["kulutusvaikutus"]["percent"] == pytest.approx(0.0)
    assert [m["month"] for m in tulos["kulutusvaikutus"]["months"]] == ["2025-01", "2025-02"]
    assert tulos["spot_reference_c_kwh"] == pytest.approx(10.0)

    rivit = {o["name"]: o for o in tulos["offers"]}
    assert list(rivit) == ["Jousto", "Pörssi"]      # halvin ensin: 9,0 vs 10,5 c/kWh
    assert rivit["Pörssi"]["energy_c_kwh"] == pytest.approx(10.5)
    assert rivit["Pörssi"]["base_fees_eur"] == pytest.approx(8.0)
    assert rivit["Pörssi"]["total_eur"] == pytest.approx(10.5 * 1416 / 100 + 8.0)
    assert rivit["Jousto"]["base_fees_eur"] == pytest.approx(5.0)
    assert tulos["notes"] == []
    assert kiinteat_hinnat == [(dt.date(2025, 1, 1), dt.date(2025, 3, 1))]


def test_run_uses_default_period_from_the_file(kahden_kuukauden_csv, kiinteat_hinnat):
    tulos = report.run(kahden_kuukauden_csv, offers=[])
    assert (tulos["period"]["start"], tulos["period"]["end"]) == ("2025-01", "2025-02")
    assert tulos["offers"] == []


def test_run_rejects_backwards_period(kahden_kuukauden_csv, kiinteat_hinnat):
    with pytest.raises(ValueError):
        report.run(kahden_kuukauden_csv, "2025-02", "2025-01", offers=[])


def test_run_rejects_empty_file(kiinteat_hinnat):
    with pytest.raises(ValueError):
        report.run("", "2025-01", "2025-02", offers=[])


def test_warning_and_skipped_months_are_reported(kahden_kuukauden_csv, monkeypatch):
    # hinnat vain tammikuulle -> helmikuu jätetään hintavertailusta
    hinnat = {}
    paiva = dt.date(2025, 1, 1)
    while paiva <= dt.date(2025, 1, 31):
        for tunti in range(24):
            hinnat[(paiva.isoformat(), tunti, 0)] = 10.0
        paiva += dt.timedelta(days=1)
    monkeypatch.setattr(spot, "ensure", lambda *a, **k: (hinnat, "spot-hinnat välimuistista"))
    tulos = report.run(kahden_kuukauden_csv, "2025-01", "2025-02", offers=[])
    assert any("välimuistista" in note for note in tulos["notes"])
    assert any("1 kuukaudelta" in note for note in tulos["notes"])
    assert [m["month"] for m in tulos["kulutusvaikutus"]["months"]] == ["2025-01"]


def test_offers_use_shipped_oomi_snapshot_by_default(kahden_kuukauden_csv, kiinteat_hinnat):
    tulos = report.run(kahden_kuukauden_csv, "2025-01", "2025-02", offers=None)
    assert tulos["offers"], "oletustarjouksia ei löytynyt"
    assert all(o["kind"] != oomi.KIND_ADDON for o in tulos["offers"])
    assert tulos["offers_fetched"] == "2026-12-27"
