"""Analyysin kokoaminen: kulutustiedosto + markkinahinnat + tarjoukset -> tulos.

Tämä on käyttöliittymän ja laskennan väli: ottaa CSV-tekstin ja kuukaudet, hakee
tarvittavat spot-hinnat välimuistiin ja palauttaa valmiin sanakirjan, jonka
käyttöliittymä piirtää sellaisenaan.
"""

from __future__ import annotations

import datetime as dt

from . import analysis, consumption
from .sources import oomi, spot


def _first_day(month: tuple[int, int]) -> dt.date:
    return dt.date(month[0], month[1], 1)


def _day_after(month: tuple[int, int]) -> dt.date:
    return _first_day((month[0] + (month[1] == 12), month[1] % 12 + 1))


def _month_label(month: tuple[int, int]) -> str:
    return f"{month[0]:04d}-{month[1]:02d}"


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

    notes: list[str] = []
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
