import datetime as dt

import pytest

from sahkosopimusneuvoja import report
from sahkosopimusneuvoja.sources import futures, oomi, spot
from sahkosopimusneuvoja.sources.oomi import Offer


@pytest.fixture
def kiinteat_hinnat(monkeypatch, tasahinnat, keinokayra):
    """Ei verkkoa: spot.ensure ja futures.ensure_curve palauttavat sovitut tiedot."""
    kutsut = []

    def fake_ensure(start, end, path=None):
        kutsut.append((start, end))
        return tasahinnat, None

    monkeypatch.setattr(spot, "ensure", fake_ensure)
    monkeypatch.setattr(futures, "ensure_curve", lambda today=None: (keinokayra, None))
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
    assert tulos["market_average_c_kwh"] == pytest.approx(10.0)
    assert tulos["seasonal_average_c_kwh"] == pytest.approx(10.0)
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


def test_warning_and_skipped_months_are_reported(kahden_kuukauden_csv, keinokayra, monkeypatch):
    # hinnat vain tammikuulle -> helmikuu jätetään hintavertailusta
    hinnat = {}
    paiva = dt.date(2025, 1, 1)
    while paiva <= dt.date(2025, 1, 31):
        for tunti in range(24):
            hinnat[(paiva.isoformat(), tunti, 0)] = 10.0
        paiva += dt.timedelta(days=1)
    monkeypatch.setattr(spot, "ensure", lambda *a, **k: (hinnat, "spot-hinnat välimuistista"))
    monkeypatch.setattr(futures, "ensure_curve", lambda today=None: (keinokayra, None))
    tulos = report.run(kahden_kuukauden_csv, "2025-01", "2025-02", offers=[])
    assert any("välimuistista" in note for note in tulos["notes"])
    assert any("1 kuukaudelta" in note for note in tulos["notes"])
    assert [m["month"] for m in tulos["kulutusvaikutus"]["months"]] == ["2025-01"]


def test_offers_use_shipped_oomi_snapshot_by_default(kahden_kuukauden_csv, kiinteat_hinnat):
    tulos = report.run(kahden_kuukauden_csv, "2025-01", "2025-02", offers=None)
    assert tulos["offers"], "oletustarjouksia ei löytynyt"
    assert all(o["kind"] != oomi.KIND_ADDON for o in tulos["offers"])
    assert tulos["offers_fetched"] == "2026-12-27"


def test_forward_price_decomposition(kahden_kuukauden_csv, kiinteat_hinnat):
    tulos = report.run(kahden_kuukauden_csv, "2025-01", "2025-02", offers=[])
    forward = tulos["forward"]
    assert forward["as_of"] == "2025-03-01"
    assert (forward["start"], forward["end"], forward["months"]) == ("2025-03", "2027-02", 24)
    assert len(forward["rows"]) == 24

    rows = forward["rows"]
    prices = [r["price"] for r in rows]
    assert forward["unweighted"] == pytest.approx(sum(prices) / 24, abs=0.01)

    # kulutus on vain tammi-helmikuussa -> painotettu hinta korkeampi kuin markkinan keskiarvo
    assert forward["seasonality"] > 0
    assert forward["weighted"] == pytest.approx(12.0)
    assert forward["with_timing"] == pytest.approx(
        forward["weighted"] + forward["timing"], abs=0.011
    )
    assert forward["timing"] == pytest.approx(
        sum(r["price"] * r["kwh"] * r["relative"] for r in rows if r["kwh"]) /
        sum(r["kwh"] for r in rows), abs=0.011
    )


def test_forward_missing_is_noted_not_fatal(kahden_kuukauden_csv, kiinteat_hinnat, monkeypatch):
    from sahkosopimusneuvoja.sources.futures import FuturesError

    def broken(today=None):
        raise FuturesError("Euronext ei vastannut")

    monkeypatch.setattr(futures, "ensure_curve", broken)
    tulos = report.run(kahden_kuukauden_csv, "2025-01", "2025-02", offers=[])
    assert tulos["forward"] is None
    assert any("Euronext" in note for note in tulos["notes"])


def test_profile_descriptors(kahden_kuukauden_csv, kiinteat_hinnat):
    profiili = report.run(kahden_kuukauden_csv, "2025-01", "2025-02", offers=[])["profile"]
    assert profiili["peak_month"] == 1
    assert profiili["peak_share"] == pytest.approx(744.0 / 1416.0, abs=1e-4)
    assert profiili["low_month"] == 2
    assert profiili["winter_share"] == pytest.approx(1.0, abs=1e-4)   # tammi + helmi
    assert profiili["summer_share"] == 0.0
    assert profiili["resolution"]["switch"] is None
    assert profiili["resolution"]["quarter_months"] == 0
    assert profiili["resolution"]["hour_months"] == 2


def test_forward_offers_and_past_decisions_are_reported(
    kahden_kuukauden_csv, kiinteat_hinnat, monkeypatch
):
    from sahkosopimusneuvoja.sources import fixed_offers

    monkeypatch.setattr(
        fixed_offers, "load_history",
        lambda: {"2025-01": {("2v määräaikainen", "K1"): 9.0}},
    )
    offers = [
        Offer("Pörssi", "spot", 0.50, "c/kWh", base_fee=4.0, fetched=None),
        Offer("Kiinteä", "kiintea", 9.00, "c/kWh", base_fee=5.0),
    ]
    tulos = report.run(kahden_kuukauden_csv, "2025-01", "2025-02", offers=offers)

    fo = tulos["forward_offers"]
    assert fo["sigma"] == pytest.approx(0.45)
    assert fo["spot_margin"] == pytest.approx(0.50)
    assert fo["breakeven"]["price"] > 0
    assert fo["winner"] in {o["name"] for o in fo["offers"]}
    porssi = next(o for o in fo["offers"] if o["kind"] == "spot")
    assert porssi["vs_spot_eur"] is None and porssi["risk"] is None
    kiintea = next(o for o in fo["offers"] if o["kind"] == "kiintea")
    assert kiintea["vs_spot_eur"] is not None
    assert 0.0 < kiintea["risk"]["p_better"] < 1.0
    assert kiintea["risk"]["worst5"] <= kiintea["risk"]["bad"] <= kiintea["risk"]["median"]

    h = tulos["history"]
    assert h["class"] == "K1"
    assert h["spot_end"] == "2025-02"
    assert [r["start"] for r in h["monthly"]] == ["2025-01"]
    assert h["monthly"][0]["months"] == 2
    assert sum(h["wins_monthly"].values()) == 1
    assert tulos["spot_reference_c_kwh"] == pytest.approx(
        tulos["seasonal_average_c_kwh"] + tulos["kulutusvaikutus"]["c_kwh"], abs=1e-3
    )
    assert "own_average_c_kwh" not in tulos
