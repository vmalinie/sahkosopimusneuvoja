"""Analyysin kokoaminen: kulutustiedosto + markkinahinnat + tarjoukset -> tulos.

Tämä on käyttöliittymän ja laskennan väli: ottaa CSV-tekstin ja kuukaudet, hakee
tarvittavat spot-hinnat välimuistiin ja palauttaa valmiin sanakirjan, jonka
käyttöliittymä piirtää sellaisenaan.
"""

from __future__ import annotations

import datetime as dt

from . import analysis, consumption, forward
from .config import TZ_LOCAL
from .sources import futures, oomi, spot


def _first_day(month: tuple[int, int]) -> dt.date:
    return dt.date(month[0], month[1], 1)


def _day_after(month: tuple[int, int]) -> dt.date:
    return _first_day((month[0] + (month[1] == 12), month[1] % 12 + 1))


def _month_label(month: tuple[int, int]) -> str:
    return f"{month[0]:04d}-{month[1]:02d}"


def _resolution_switch(readings: list[consumption.Reading]) -> str | None:
    switch = consumption.resolution_switch(readings)
    if switch is None:
        return None
    when = switch[0].astimezone(TZ_LOCAL)
    return when.strftime("%Y-%m-%d")


def _forward_dict(result: forward.ForwardResult | None) -> dict | None:
    if result is None:
        return None
    return {
        "as_of": result.as_of.isoformat(),
        "start": _month_label(result.start),
        "end": _month_label(result.end),
        "months": len(result.months),
        "unweighted": round(result.unweighted, 2),
        "weighted": round(result.weighted, 2),
        "with_timing": round(result.with_timing, 2),
        "seasonality": round(result.seasonality, 2),
        "timing": round(result.timing, 2),
        "observations": {str(m): n for m, n in sorted(result.observations.items())},
        "rows": [
            {
                "month": row.key,
                "price": round(row.price, 2),
                "kind": row.kind,
                "kwh": round(row.kwh, 1),
                "relative": round(row.relative, 3),
                "price_with_timing": round(row.price_with_timing, 2),
            }
            for row in result.months
        ],
    }


def run(
    csv_text: str,
    start: str | tuple[int, int] | None = None,
    end: str | tuple[int, int] | None = None,
    offers: list[oomi.Offer] | None = None,
) -> dict:
    """Laske koko analyysi ja palauta JSON-yhteensopiva sanakirja."""
    readings = consumption.parse_text(csv_text, name="kulutustiedosto")
    start_month = analysis.parse_month(start) if isinstance(start, str) else start
    end_month = analysis.parse_month(end) if isinstance(end, str) else end
    if start_month is None:
        start_month = readings[0].month
    if end_month is None:
        end_month = readings[-1].month
    if end_month < start_month:
        raise analysis.AnalysisError("ajanjakson loppu on ennen alkua")

    prof = analysis.profile(readings, start_month, end_month)
    prices, warning = spot.ensure(_first_day(prof.start), _day_after(prof.end))
    months = analysis.month_prices(readings, prices, prof.start, prof.end)
    months_in_period = analysis.calendar_months(prof.start, prof.end)

    candidates = offers if offers is not None else oomi.comparable(oomi.load_snapshot())
    costs = analysis.price_offers(candidates, months, months_in_period)

    forward_result: forward.ForwardResult | None = None
    notes: list[str] = []
    try:
        curve, curve_warning = futures.ensure_curve()
        forward_result = forward.implied_price(prof, months, curve)
        if curve_warning:
            notes.append(curve_warning)
    except (futures.FuturesError, forward.ForwardError) as exc:
        notes.append(f"futuurimarkkinan hintaa ei laskettu: {exc}")

    if warning:
        notes.append(warning)
    if len(months) < months_in_period:
        notes.append(
            f"{months_in_period - len(months)} kuukaudelta ei löytynyt sekä kulutusta että "
            "hintoja; ne jätettiin hintavertailusta."
        )

    return {
        "period": {
            "start": _month_label(prof.start),
            "end": _month_label(prof.end),
            "months": months_in_period,
            "kwh": round(prof.total_kwh, 1),
        },
        "profile": {
            "annual_kwh": round(prof.annual_kwh, 1),
            "total_kwh": round(prof.total_kwh, 1),
            "shares": [
                {
                    "month": month,
                    "share": round(prof.shares[month], 4),
                    "kwh": round(prof.by_month[month], 1),
                }
                for month in sorted(prof.shares)
            ],
            "hourly": [round(prof.hourly[hour], 3) for hour in range(24)],
            "peak_month": prof.peak_month,
            "peak_share": round(prof.peak_share, 4),
            "low_month": prof.low_month,
            "low_share": round(prof.low_share, 4),
            "winter_share": round(prof.winter_share, 4),
            "summer_share": round(prof.summer_share, 4),
            "style": prof.style,
            "resolution_switch": _resolution_switch(readings),
        },
        "kulutusvaikutus": {
            "c_kwh": round(analysis.average_kulutusvaikutus(months), 3),
            "percent": round(analysis.kulutusvaikutus_percent(months), 2),
            "months": [
                {
                    "month": f"{m.year:04d}-{m.month:02d}",
                    "kwh": round(m.kwh, 1),
                    "weighted": round(m.weighted, 3),
                    "simple": round(m.simple, 3),
                    "kv": round(m.kv, 3),
                    "coverage": round(m.coverage, 3),
                }
                for m in months
            ],
        },
        "spot_reference_c_kwh": round(analysis.spot_reference(months), 3),
        "forward": _forward_dict(forward_result),
        "offers": [
            {
                "name": cost.offer.name,
                "kind": cost.offer.kind,
                "price": cost.offer.price,
                "campaign": cost.offer.campaign,
                "base_fee": cost.offer.base_fee,
                "free_months": cost.offer.free_months,
                "energy_c_kwh": round(cost.energy_c_kwh, 2),
                "base_fees_eur": round(cost.base_fees_eur, 2),
                "total_eur": round(cost.total_eur, 2),
            }
            for cost in costs
        ],
        "offers_fetched": (
            costs[0].offer.fetched.isoformat() if costs and costs[0].offer.fetched else None
        ),
        "notes": notes,
    }
