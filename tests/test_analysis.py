import datetime as dt

import pytest

from sahkosopimusneuvoja import analysis
from sahkosopimusneuvoja.consumption import Reading
from sahkosopimusneuvoja.sources.oomi import Offer

UTC = dt.timezone.utc


def reading(day: int, hour: int, kwh: float, minute: int = 0, resolution: str = "PT1H") -> Reading:
    return Reading(start=dt.datetime(2025, 1, day, hour, minute, tzinfo=UTC), kwh=kwh, resolution=resolution)


def offer(name, kind, price, **kwargs) -> Offer:
    return Offer(name=name, kind=kind, price=price, unit="c/kWh", **kwargs)


def day_prices(price_of_hour, day: str = "2025-01-02") -> dict[tuple[str, int, int], float]:
    """Yhden paikallisen päivän tuntihinnat; 1.1.2025 klo 22 UTC = 2.1.2025 klo 0 paikallista."""
    return {(day, hour, 0): price_of_hour(hour) for hour in range(24)}


# --- profiili ---------------------------------------------------------------


def test_profile_monthly_shares_average_over_years():
    readings = [
        Reading(dt.datetime(2024, 1, 15, 22, tzinfo=UTC), 1000.0, "PT1H"),   # paikallinen 16.1.2024 00:00
        Reading(dt.datetime(2025, 1, 15, 22, tzinfo=UTC), 2000.0, "PT1H"),   # paikallinen 16.1.2025 00:00
        Reading(dt.datetime(2024, 7, 15, 9, tzinfo=UTC), 600.0, "PT1H"),     # paikallinen 15.7.2024 11:00
    ]
    prof = analysis.profile(readings, (2024, 1), (2025, 12))
    assert prof.by_month[1] == pytest.approx(1500.0)      # tammikuu keskiarvo kahdelta vuodelta
    assert prof.by_month[7] == pytest.approx(600.0)       # heinäkuu yhdeltä vuodelta
    assert prof.annual_kwh == pytest.approx(2100.0)
    assert prof.total_kwh == pytest.approx(3600.0)
    assert prof.shares[1] == pytest.approx(1500.0 / 2100.0)
    assert sum(prof.shares.values()) == pytest.approx(1.0)
    assert prof.start == (2024, 1) and prof.end == (2025, 1)


def test_profile_hourly_is_average_per_hour():
    readings = [
        Reading(dt.datetime(2025, 1, 1, 22, tzinfo=UTC), 2.0, "PT1H"),   # paikallinen klo 0
        Reading(dt.datetime(2025, 1, 2, 22, tzinfo=UTC), 4.0, "PT1H"),   # paikallinen klo 0, toinen päivä
        Reading(dt.datetime(2025, 1, 2, 12, tzinfo=UTC), 3.0, "PT1H"),   # paikallinen klo 14
    ]
    prof = analysis.profile(readings)
    assert prof.hourly[0] == pytest.approx(3.0)           # 6 kWh / 2 tuntia
    assert prof.hourly[14] == pytest.approx(3.0)          # 3 kWh / 1 tunti
    assert prof.hourly[5] == 0.0


def test_profile_hourly_uses_helsinki_daylight_time():
    # Heinäkuussa Suomi on UTC+3: 3.7.2025 klo 03 UTC on klo 6 paikallista.
    readings = [Reading(dt.datetime(2025, 7, 3, 3, tzinfo=UTC), 5.0, "PT1H")]
    prof = analysis.profile(readings)
    assert prof.hourly[6] == pytest.approx(5.0)
    assert prof.hourly[5] == 0.0


def test_profile_hourly_is_a_rate_with_quarter_hours():
    readings = [
        Reading(dt.datetime(2025, 1, 1, 22, m, tzinfo=UTC), 0.25, "PT15M") for m in (0, 15, 30, 45)
    ]
    prof = analysis.profile(readings)
    assert prof.hourly[0] == pytest.approx(1.0)           # 1 kWh / 1 tunti


def test_profile_empty_selection_is_an_error():
    with pytest.raises(analysis.AnalysisError):
        analysis.profile([])


# --- kulutusvaikutus --------------------------------------------------------


def test_kulutusvaikutus_hourly_reading():
    # hinnat 10..33 c/kWh, yksinkertainen keskiarvo 21,5
    prices = day_prices(lambda hour: 10.0 + hour)
    readings = [reading(1, 22, 1.0), reading(2, 10, 1.0)]      # paikallinen 2.1. klo 0 ja klo 12
    months = analysis.month_prices(readings, prices, (2025, 1), (2025, 1))
    assert len(months) == 1
    month = months[0]
    assert month.simple == pytest.approx(21.5)
    assert month.kwh == pytest.approx(2.0)
    assert month.coverage == pytest.approx(1.0)
    weighted = sum(p for _k, p in [(0, 10.0), (12, 22.0)]) / 2
    assert month.weighted == pytest.approx(weighted)
    assert month.kv == pytest.approx(weighted - 21.5)
    assert month.ratio == pytest.approx(weighted / 21.5)


def test_hourly_reading_pays_mean_of_quarter_hours():
    prices = {
        ("2025-01-02", 0, 0): 10.0,
        ("2025-01-02", 0, 15): 20.0,
        ("2025-01-02", 0, 30): 30.0,
        ("2025-01-02", 0, 45): 40.0,
    }
    readings = [reading(1, 22, 1.0)]                            # paikallinen 2.1.2025 klo 0
    month = analysis.month_prices(readings, prices, (2025, 1), (2025, 1))[0]
    assert month.weighted == pytest.approx(25.0)
    assert month.simple == pytest.approx(25.0)
    assert month.kv == pytest.approx(0.0)


def test_quarter_reading_pays_its_own_quarter():
    prices = {("2025-01-02", 0, minute): price for minute, price in ((0, 10.0), (15, 20.0), (30, 30.0), (45, 40.0))}
    readings = [
        Reading(dt.datetime(2025, 1, 1, 22, 0, tzinfo=UTC), 1.0, "PT15M"),
        Reading(dt.datetime(2025, 1, 1, 22, 15, tzinfo=UTC), 3.0, "PT15M"),
    ]
    month = analysis.month_prices(readings, prices, (2025, 1), (2025, 1))[0]
    assert month.weighted == pytest.approx((1 * 10.0 + 3 * 20.0) / 4)
    assert month.kv == pytest.approx(17.5 - 25.0)


def test_month_prices_counts_hourly_prices():
    prices = {
        ("2025-01-02", 0, 0): 10.0,
        ("2025-01-02", 0, 15): 20.0,
        ("2025-01-02", 0, 30): 30.0,
        ("2025-01-02", 0, 45): 40.0,
    }
    months = analysis.month_prices([reading(1, 22, 1.0)], prices, (2025, 1), (2025, 1))
    assert months[0].hours == 1.0                    # neljä varttia = yksi tunti
    assert months[0].simple == pytest.approx(25.0)


def test_market_and_seasonal_average():
    months = [
        analysis.MonthPrice(2025, 1, 100.0, 9.0, 10.0, -1.0, 0.9, 1.0, 744.0),
        analysis.MonthPrice(2025, 7, 300.0, 5.0, 4.0, 1.0, 1.25, 1.0, 744.0),
    ]
    assert analysis.market_average(months) == pytest.approx(7.0)            # (10 + 4) / 2
    assert analysis.seasonal_average(months) == pytest.approx(5.5)          # (10*100 + 4*300) / 400
    assert analysis.spot_reference(months) == pytest.approx(
        analysis.seasonal_average(months) + analysis.average_kulutusvaikutus(months)
    )


def test_month_without_enough_price_coverage_is_dropped():
    prices = day_prices(lambda hour: 20.0)                      # hinnat vain 2.1.2025 paikalliselle päivälle
    readings = [reading(1, 22, 1.0), reading(20, 12, 1.0)]      # jälkimmäiselle ei hintaa
    months = analysis.month_prices(readings, prices, (2025, 1), (2025, 1))
    assert len(months) == 1
    assert months[0].coverage == pytest.approx(0.5)


def test_no_prices_at_all_is_an_error():
    readings = [reading(1, 22, 1.0)]
    with pytest.raises(analysis.AnalysisError):
        analysis.month_prices(readings, {}, (2025, 1), (2025, 1))


def test_average_kulutusvaikutus_is_consumption_weighted():
    months = [
        analysis.MonthPrice(2025, 1, 100.0, 9.0, 10.0, -1.0, 0.9, 1.0),
        analysis.MonthPrice(2025, 2, 300.0, 10.5, 10.0, 0.5, 1.05, 1.0),
    ]
    assert analysis.average_kulutusvaikutus(months) == pytest.approx(0.125)
    assert analysis.kulutusvaikutus_percent(months) == pytest.approx(
        100 * 0.125 / ((9.0 * 100 + 10.5 * 300) / 400)
    )


# --- sopimukset -------------------------------------------------------------


def one_month(month: int = 1, kwh: float = 100.0, weighted: float = 8.0,
              kv: float = -1.0, simple: float = 9.0) -> analysis.MonthPrice:
    return analysis.MonthPrice(2025, month, kwh, weighted, simple, kv, weighted / simple, 1.0)


def test_energy_price_by_product_type():
    month = one_month()
    spot = offer("Pörssi", "spot", 0.5)
    hybrid = offer("Jousto", "hybridi", 9.0)
    fixed = offer("Kiinteä", "kiintea", 10.0)
    seasonal = offer("Sesonki", "kausi", 12.0, summer_margin=0.5)
    assert analysis.energy_price(spot, month) == pytest.approx(8.5)
    assert analysis.energy_price(hybrid, month) == pytest.approx(8.0)      # 9,0 + (-1,0)
    assert analysis.energy_price(fixed, month) == pytest.approx(10.0)
    winter = one_month(month=1)
    summer = one_month(month=7)
    assert analysis.energy_price(seasonal, winter) == pytest.approx(12.0)
    assert analysis.energy_price(seasonal, summer) == pytest.approx(8.5)   # pörssi + 0,5
    assert analysis.energy_price(offer("Lisä", "lisapalvelu", 1.0), month) is None


def test_base_fees_use_free_months_first():
    campaign = offer("Jousto", "hybridi", 9.0, base_fee=5.90, free_months=4)
    assert analysis.base_fees(campaign, 3) == 0.0
    assert analysis.base_fees(campaign, 4) == 0.0
    assert analysis.base_fees(campaign, 12) == pytest.approx(5.90 * 8)
    assert analysis.base_fees(offer("Kiinteä", "kiintea", 9.0, base_fee=4.96), 12) == pytest.approx(4.96 * 12)


def test_price_offers_sorted_cheapest_first_and_base_fees_included():
    month = one_month(kwh=100.0, weighted=8.0, kv=-1.0, simple=9.0)
    offers = [
        offer("Kiinteä", "kiintea", 10.0),
        offer("Pörssi", "spot", 0.5, base_fee=5.0),
        offer("Jousto", "hybridi", 8.0, base_fee=5.0, free_months=1),
    ]
    costs = analysis.price_offers(offers, [month], months_in_period=2)
    assert [c.offer.name for c in costs] == ["Kiinteä", "Jousto", "Pörssi"]
    by_name = {c.offer.name: c for c in costs}
    assert by_name["Pörssi"].energy_c_kwh == pytest.approx(8.5)
    assert by_name["Pörssi"].total_eur == pytest.approx(8.5 * 100 / 100 + 5.0 * 2)
    assert by_name["Jousto"].energy_c_kwh == pytest.approx(7.0)
    assert by_name["Jousto"].base_fees_eur == pytest.approx(5.0)            # yksi ilmainen kuukausi
    assert by_name["Kiinteä"].total_eur == pytest.approx(10.0)


def test_kulutusvaikutus_cancels_between_spot_and_hybrid():
    spot = offer("Pörssi", "spot", 0.5)
    hybrid = offer("Jousto", "hybridi", 10.0)
    # sama kuukausi, mutta kulutus painottuu eri tavoilla -> kv muuttuu
    for weighted, kv in ((8.0, -1.0), (12.0, 3.0)):
        month = one_month(weighted=weighted, kv=kv, simple=weighted - kv)
        costs = {c.offer.name: c for c in analysis.price_offers([spot, hybrid], [month], 1)}
        difference = costs["Pörssi"].energy_c_kwh - costs["Jousto"].energy_c_kwh
        # simple + marginaali - kiinteä hinta = (weighted - kv) + 0,5 - 10
        assert difference == pytest.approx(month.simple + 0.5 - 10.0)


def test_spot_reference_and_calendar_months():
    months = [one_month(1, 100.0, 8.0), one_month(2, 300.0, 10.0)]
    assert analysis.spot_reference(months) == pytest.approx(9.5)
    assert analysis.calendar_months((2024, 11), (2025, 2)) == 4
    assert analysis.parse_month("2024-03") == (2024, 3)
    with pytest.raises(analysis.AnalysisError):
        analysis.parse_month("maaliskuu")
