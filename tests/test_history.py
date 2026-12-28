import pytest

from sahkosopimusneuvoja import history
from sahkosopimusneuvoja.analysis import MonthPrice
from sahkosopimusneuvoja.config import from_month_index, month_index

TYYPPI = (history.CONTRACT_TYPE, history.CONSUMPTION_CLASS)


def _kuukausi(vuosi: int, kuukausi: int, simple: float = 10.0, kv: float = 0.0,
              coverage: float = 1.0) -> MonthPrice:
    return MonthPrice(
        year=vuosi, month=kuukausi, kwh=1000.0, weighted=simple + kv, simple=simple,
        kv=kv, ratio=(simple + kv) / simple, coverage=coverage,
    )


def _sarja(alku: tuple[int, int], kk: int) -> list[MonthPrice]:
    index = month_index(*alku)
    return [_kuukausi(*from_month_index(index + i)) for i in range(kk)]


def _nimi(kuukausi: MonthPrice) -> str:
    return f"{kuukausi.year}-{kuukausi.month:02d}"


def test_quarterly_vintages_are_spaced_three_months_and_leave_out_the_last_year():
    kuut = _sarja((2024, 1), 27)          # 2024-01 ... 2026-03
    historia = {_nimi(k): {TYYPPI: 8.0} for k in kuut}
    tulos = history.vintages(kuut, historia, 0.5, lambda p: 0.0)
    alut = [r.start for r in tulos["quarterly"]]
    assert alut[:4] == ["2024-01", "2024-04", "2024-07", "2024-10"]
    assert alut == sorted(alut)
    assert all(int(r[:4]) * 12 + int(r[5:]) <= 2026 * 12 + 3 - 12 for r in alut)
    assert [r.start for r in tulos["monthly"]] == [
        "2025-04", "2025-05", "2025-06", "2025-07", "2025-08", "2025-09",
        "2025-10", "2025-11", "2025-12", "2026-01", "2026-02", "2026-03",
    ]
    assert not set(r.start for r in tulos["monthly"]) & set(alut)


def test_window_is_capped_at_24_months_and_shortened_at_the_end():
    kuut = _sarja((2024, 1), 27)
    historia = {_nimi(k): {TYYPPI: 8.0} for k in kuut}
    tulos = history.vintages(kuut, historia, 0.5, lambda p: 0.0)
    pisin = max(tulos["quarterly"] + tulos["monthly"], key=lambda r: r.months)
    assert pisin.months == 24
    assert pisin.start == "2024-01"
    lyhin = min(tulos["quarterly"] + tulos["monthly"], key=lambda r: r.months)
    assert lyhin.months < 24


def test_costs_follow_the_three_formulas():
    kuut = _sarja((2024, 1), 15)          # 2024-01 ... 2025-03
    historia = {"2024-01": {TYYPPI: 9.0}}
    tulos = history.vintages(kuut, historia, 0.5, lambda p: 0.0)
    rivi = tulos["quarterly"][0]
    assert rivi.start == "2024-01"
    assert rivi.months == 15
    assert rivi.spot_eur == pytest.approx((10.0 + 0.5) * 1000 * 15 / 100)
    assert rivi.hybrid_eur == pytest.approx((9.0 - 0.8) * 1000 * 15 / 100)
    assert rivi.fixed_eur == pytest.approx(9.0 * 1000 * 15 / 100)
    assert rivi.winner == "hybrid"
    assert rivi.hybrid_gain == pytest.approx(rivi.spot_eur - rivi.hybrid_eur)


def test_missing_kv_uses_the_fallback_ratio():
    kuut = _sarja((2024, 1), 15)
    kuut[0] = _kuukausi(2024, 1, coverage=0.0)
    historia = {"2024-01": {TYYPPI: 12.0}}
    tulos = history.vintages(kuut, historia, 0.5, lambda p: (0.9 - 1.0) * p)
    rivi = tulos["quarterly"][0]
    odotettu = (10.0 + 0.5 - 1.0) * 10.0 + 14 * (10.0 + 0.5) * 10.0
    assert rivi.spot_eur == pytest.approx(odotettu)


def test_consumption_class_is_always_l2():
    kuut = _sarja((2024, 1), 14)
    historia = {_nimi(k): {(history.CONTRACT_TYPE, "L2"): 8.0} for k in kuut}
    tulos = history.vintages(kuut, historia, 0.5, lambda p: 0.0)
    assert tulos["class"] == "L2"
    assert tulos["monthly"] and tulos["monthly"][0].fixed_price == 8.0
