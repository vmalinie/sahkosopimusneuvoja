import datetime as dt

import pytest

from sahkosopimusneuvoja import analysis, forward
from sahkosopimusneuvoja.sources.futures import ForwardCurve


def profiili(shares: dict[int, float]) -> analysis.Profile:
    """Keinoprofiili: kuukausiosuudet suoraan (annual_kwh = 12 000 kWh)."""
    annual = 12000.0
    by_month = {month: share * annual for month, share in shares.items()}
    return analysis.Profile(
        start=(2025, 1),
        end=(2025, 12),
        months=(),
        by_month=by_month,
        shares=shares,
        annual_kwh=annual,
        total_kwh=annual,
        hourly={hour: 0.0 for hour in range(24)},
        peak_month=max(shares, key=shares.get),
        peak_share=max(shares.values()),
        low_month=min(shares, key=shares.get),
        low_share=min(shares.values()),
        winter_share=0.0,
        summer_share=0.0,
        style="melko kausiluontoinen",
    )


def hinnat(months: list[str], price: float = 10.0) -> ForwardCurve:
    return ForwardCurve(as_of=dt.date(2026, 12, 24), prices={key: (price, "month") for key in months})


def kuukausiparvi(start: tuple[int, int], count: int) -> list[str]:
    from sahkosopimusneuvoja.config import from_month_index, month_index

    alku = month_index(*start)
    return [f"{y:04d}-{m:02d}" for y, m in (from_month_index(alku + i) for i in range(count))]


def test_relative_by_month_is_mean_of_calendar_month_ratios():
    months = [
        analysis.MonthPrice(2025, 1, 100.0, 9.0, 10.0, -1.0, 0.90, 1.0),
        analysis.MonthPrice(2026, 1, 100.0, 9.5, 10.0, -0.5, 0.95, 1.0),
        analysis.MonthPrice(2025, 7, 100.0, 10.2, 10.0, 0.2, 1.02, 1.0),
    ]
    relative, observations = forward.relative_by_month(months)
    assert relative[1] == pytest.approx(-0.075)          # (0,90 + 0,95) / 2 - 1
    assert relative[7] == pytest.approx(0.02)
    assert observations == {1: 2, 7: 1}


def test_implied_price_on_flat_curve_equals_curve_price():
    curve = hinnat(kuukausiparvi((2026, 12), 24), price=10.0)
    prof = profiili({m: 1 / 12 for m in range(1, 13)})
    months = [analysis.MonthPrice(2025, m, 1000.0, 9.0, 10.0, -1.0, 0.90, 1.0) for m in range(1, 13)]
    result = forward.implied_price(prof, months, curve)
    assert result.unweighted == pytest.approx(10.0)
    assert result.weighted == pytest.approx(10.0)
    assert result.with_timing == pytest.approx(9.0)      # kaikki kk: kerroin 0,90
    assert result.timing == pytest.approx(-1.0)
    assert result.seasonality == pytest.approx(0.0)


def test_seasonality_is_the_winter_weighting():
    # talvella kallis hinta, kulutus painottuu tammikuuhun
    prices = {key: (20.0 if key.endswith(("-01", "-02", "-03", "-11", "-12")) else 5.0, "month")
              for key in kuukausiparvi((2026, 12), 24)}
    curve = ForwardCurve(as_of=dt.date(2026, 12, 24), prices=prices)
    prof = profiili({1: 0.4, 7: 0.1, **{m: 0.05 for m in range(2, 13) if m != 7}})
    months = [analysis.MonthPrice(2025, 1, 1000.0, 10.0, 10.0, 0.0, 1.0, 1.0)]
    result = forward.implied_price(prof, months, curve)
    assert result.unweighted == pytest.approx((20 * 5 + 5 * 7) / 12)
    assert result.seasonality > 0
    assert result.weighted == pytest.approx(
        sum(r.price * r.kwh for r in result.months) / sum(r.kwh for r in result.months)
    )


def test_horizon_starts_after_the_profile_and_needs_cover():
    curve = hinnat(kuukausiparvi((2026, 12), 24))
    prof = profiili({1: 1.0})
    months = [analysis.MonthPrice(2025, 1, 1000.0, 10.0, 10.0, 0.0, 1.0, 1.0)]
    result = forward.implied_price(prof, months, curve)
    # profiili päättyy 2025-12, mutta käyrä alkaa vasta 2026-12 -> aloitetaan käyrän alusta
    assert result.start == (2026, 12)
    assert result.end == (2028, 11)
    assert len(result.months) == 24

    with pytest.raises(forward.ForwardError):
        forward.implied_price(prof, months, hinnat(["2020-01"]))


def test_short_curve_gives_a_shorter_horizon():
    curve = hinnat(kuukausiparvi((2026, 12), 6))
    prof = profiili({1: 1.0})
    months = [analysis.MonthPrice(2025, 1, 1000.0, 10.0, 10.0, 0.0, 1.0, 1.0)]
    result = forward.implied_price(prof, months, curve)
    assert len(result.months) == 6
    assert result.start == (2026, 12)
