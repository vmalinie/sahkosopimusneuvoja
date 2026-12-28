"""Analyysin kokoaminen: kulutustiedosto + markkinahinnat + tarjoukset -> tulos.

Tämä on käyttöliittymän ja laskennan väli: ottaa CSV-tekstin ja kuukaudet, hakee
tarvittavat spot-hinnat välimuistiin ja palauttaa valmiin sanakirjan, jonka
käyttöliittymä piirtää sellaisenaan.
"""

from __future__ import annotations

import datetime as dt

from . import analysis, consumption, forward, forward_offers, history
from .config import TZ_LOCAL
from .sources import fixed_offers, futures, oomi, spot


def _first_day(month: tuple[int, int]) -> dt.date:
    return dt.date(month[0], month[1], 1)


def _day_after(month: tuple[int, int]) -> dt.date:
    return _first_day((month[0] + (month[1] == 12), month[1] % 12 + 1))


def _month_label(month: tuple[int, int]) -> str:
    return f"{month[0]:04d}-{month[1]:02d}"


def _resolution(
    readings: list[consumption.Reading], start: tuple[int, int], end: tuple[int, int]
) -> dict:
    """Mittausvälin vaihdos ja kuinka monelle kuukaudelle kumpi hinta joudutaan ottamaan."""
    switch = consumption.resolution_switch(readings)
    per_month = analysis.resolution_months(readings, start, end)
    quarter = sum(1 for seconds in per_month.values() if seconds <= 900)
    return {
        "switch": switch[0].astimezone(TZ_LOCAL).strftime("%Y-%m-%d") if switch else None,
        "before_minutes": round(switch[1] / 60) if switch else None,
        "after_minutes": round(switch[2] / 60) if switch else None,
        "quarter_months": quarter,
        "hour_months": len(per_month) - quarter,
    }


def _forward_offers_dict(
    costs: list[forward_offers.HorizonCost], sigma: float, margin: float
) -> dict:
    if not costs:
        return {"offers": [], "sigma": sigma, "spot_margin": margin, "breakeven": None}
    winner = forward_offers.recommend(costs)
    cheapest = next(
        (cost for cost in costs if cost.breakeven_spot is not None), None
    )
    return {
        "sigma": sigma,
        "spot_margin": margin,
        "breakeven": (
            {
                "offer": cheapest.offer.name,
                "kind": cheapest.offer.kind,
                "price": round(cheapest.breakeven_spot, 2),
            }
            if cheapest
            else None
        ),
        "winner": winner["winner"],
        "stay_on_spot": not winner["winning"],
        "offers": [
            {
                "name": cost.offer.name,
                "kind": cost.offer.kind,
                "price": cost.offer.price,
                "campaign": cost.offer.campaign,
                "base_fee": cost.offer.base_fee,
                "free_months": cost.offer.free_months,
                "months": cost.months,
                "effective_c_kwh": round(cost.effective_c_kwh, 2),
                "base_fees_eur": round(cost.base_fees_eur, 2),
                "total_eur": round(cost.total_eur, 2),
                "vs_spot_eur": (
                    round(cost.vs_spot_eur, 2) if cost.vs_spot_eur is not None else None
                ),
                "breakeven_spot": (
                    round(cost.breakeven_spot, 2) if cost.breakeven_spot is not None else None
                ),
                "risk": (
                    {key: round(value, 4) for key, value in cost.risk.items()}
                    if cost.risk
                    else None
                ),
            }
            for cost in costs
        ],
    }


def _history_dict(result: dict, spot_end: str | None) -> dict:
    rows = result["quarterly"] + result["monthly"]

    def row_dict(row: history.VintageRow) -> dict:
        return {
            "start": row.start,
            "fixed_price": round(row.fixed_price, 2),
            "months": row.months,
            "spot_eur": round(row.spot_eur, 0),
            "hybrid_eur": round(row.hybrid_eur, 0),
            "fixed_eur": round(row.fixed_eur, 0),
            "winner": row.winner,
            "hybrid_gain": round(row.hybrid_gain, 0),
        }

    def wins(rows: list[history.VintageRow]) -> dict:
        counts = {"spot": 0, "hybrid": 0, "fixed": 0}
        for row in rows:
            counts[row.winner] += 1
        return counts

    wins_hybrid = [row for row in rows if row.winner == "hybrid"]
    best = max(wins_hybrid, key=lambda row: row.hybrid_gain) if wins_hybrid else None
    worst = min(rows, key=lambda row: row.hybrid_gain) if rows else None
    return {
        "class": result["class"],
        "spot_end": spot_end,
        "hybrid_discount": history.HYBRID_DISCOUNT,
        "quarterly": [row_dict(row) for row in result["quarterly"]],
        "monthly": [row_dict(row) for row in result["monthly"]],
        "wins_quarterly": wins(result["quarterly"]),
        "wins_monthly": wins(result["monthly"]),
        "best": (
            {"start": best.start, "gain": round(best.hybrid_gain, 0)} if best else None
        ),
        "worst": (
            {"start": worst.start, "gain": round(abs(worst.hybrid_gain), 0)}
            if worst and worst.hybrid_gain < 0 else None
        ),
    }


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

    candidates = oomi.drop_short_terms(
        offers if offers is not None else oomi.comparable(oomi.load_snapshot())
    )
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

    off_forward: list[forward_offers.HorizonCost] = []
    if forward_result is not None:
        off_forward = forward_offers.price_offers(candidates, forward_result)
    spot_margin = next(
        (offer.price for offer in candidates if offer.kind == oomi.KIND_SPOT), 0.0
    )

    timing = analysis.timing_ratio(readings, prof.shares)
    try:
        fixed_history = fixed_offers.load_history()
        past = history.vintages(
            months, fixed_history, spot_margin,
            lambda price: (timing - 1.0) * price,
        )
    except fixed_offers.HistoryError as exc:
        past = {"quarterly": [], "monthly": [], "class": None}
        notes.append(f"menneitä päätöksiä ei laskettu: {exc}")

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
            "resolution": _resolution(readings, prof.start, prof.end),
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
        "market_average_c_kwh": round(analysis.market_average(months), 3),
        "seasonal_average_c_kwh": round(analysis.seasonal_average(months), 3),
        "spot_reference_c_kwh": round(analysis.spot_reference(months), 3),
        "forward": _forward_dict(forward_result),
        "forward_offers": _forward_offers_dict(off_forward, forward_offers.SIGMA, spot_margin),
        "history": _history_dict(past, _month_label(months[-1].key) if months else None),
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
