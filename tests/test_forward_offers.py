"""Tarjousten hinnoittelu futuurihorisontilla (§3 ja §4)."""

import datetime as dt

import pytest

from sahkosopimusneuvoja import forward_offers
from sahkosopimusneuvoja.forward import ForwardMonth, ForwardResult
from sahkosopimusneuvoja.sources.oomi import Offer


def _kuukausi(year: int, month: int, price: float, kwh: float, relative: float) -> ForwardMonth:
    return ForwardMonth(year, month, price, "month", kwh, relative)


def _horisontti(kuut: list[ForwardMonth]) -> ForwardResult:
    kokonais = sum(k.kwh for k in kuut)
    unweighted = sum(k.price for k in kuut) / len(kuut)
    weighted = sum(k.kwh * k.price for k in kuut) / kokonais
    timing = sum(k.kwh * k.price * k.relative for k in kuut) / kokonais
    return ForwardResult(
        as_of=dt.date(2026, 12, 24), months=tuple(kuut), unweighted=unweighted,
        weighted=weighted, with_timing=weighted + timing,
        observations={k.month: 1 for k in kuut},
    )


def test_month_price_adds_the_kulutusvaikutus_instead_of_multiplying():
    kuukausi = _kuukausi(2027, 1, 10.0, 2000.0, -0.10)      # kv = -1,0 c/kWh
    porssi = Offer("Pörssi", "spot", 0.60, "c/kWh", base_fee=4.0)
    hybridi = Offer("Hybridi", "hybridi", 9.19, "c/kWh", base_fee=4.0)
    assert forward_offers.month_price(porssi, kuukausi) == pytest.approx(9.60)
    assert forward_offers.month_price(hybridi, kuukausi) == pytest.approx(8.19)


def test_hybrid_effective_is_the_fixed_price_plus_the_forward_timing_line():
    kuut = [
        _kuukausi(2027, 1, 10.0, 3000.0, -0.10),
        _kuukausi(2027, 2, 8.0, 1000.0, 0.05),
    ]
    horisontti = _horisontti(kuut)
    hybridi = Offer("Hybridi", "hybridi", 9.19, "c/kWh", base_fee=4.0)
    cost = forward_offers.price_offers([hybridi], horisontti)[0]
    assert cost.effective_c_kwh == pytest.approx(
        9.19 + horisontti.with_timing - horisontti.weighted
    )


def test_spot_effective_is_the_timing_line_plus_the_margin():
    kuut = [
        _kuukausi(2027, 1, 10.0, 3000.0, -0.10),
        _kuukausi(2027, 2, 8.0, 1000.0, 0.05),
    ]
    horisontti = _horisontti(kuut)
    porssi = Offer("Pörssi", "spot", 0.60, "c/kWh", base_fee=4.0)
    cost = forward_offers.price_offers([porssi], horisontti)[0]
    assert cost.effective_c_kwh == pytest.approx(horisontti.with_timing + 0.60)
