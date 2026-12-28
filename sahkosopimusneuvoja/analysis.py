"""Laskenta: kulutusprofiili, kulutusvaikutus ja sopimusten hinnat.

Kaikki hinnat ovat kuluttajahintoja eli c/kWh sisältäen arvonlisäveron. Kuukausisummat
on ryhmitelty paikallisen ajan (UTC+2) mukaan kuten consumption.py:ssä; tuntijakauma
käyttää Suomen todellista kelloa (kesäaika mukana).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from . import consumption
from .config import HELSINKI
from .consumption import Reading
from .sources import oomi, spot
from .sources.oomi import Offer

WINTER_MONTHS = (11, 12, 1, 2, 3)
MIN_COVERAGE = 0.5                 # vähintään puolet kuukauden tunneista hinnoiteltava

# Kausijaottelu ja tyypilliset vuorokausimuodot hintojen arvioimiseen kuukausille, joilta
# ei ole mitattua kulutusvaikutusta (keskiarvo 1 kussakin kaudessa).
SEASONS = {"talvi": (11, 12, 1, 2, 3), "kesä": (5, 6, 7, 8, 9), "välikausi": (4, 10)}
PRICE_SHAPES = {
    "talvi": [0.85, 0.75, 0.65, 0.62, 0.65, 0.80, 1.00, 1.20, 1.25, 1.15, 1.00, 0.95,
              0.90, 0.85, 0.85, 0.95, 1.15, 1.35, 1.40, 1.30, 1.20, 1.10, 1.00, 0.90],
    "kesä": [0.88, 0.82, 0.78, 0.76, 0.76, 0.80, 0.86, 0.94, 0.98, 0.88, 0.72, 0.62,
             0.56, 0.56, 0.60, 0.68, 0.80, 1.00, 1.18, 1.28, 1.22, 1.12, 1.02, 0.94],
}
PRICE_SHAPES["välikausi"] = [
    (PRICE_SHAPES["talvi"][h] + PRICE_SHAPES["kesä"][h]) / 2 for h in range(24)
]


class AnalysisError(ValueError):
    """Laskentaa ei voitu tehdä annetuilla tiedoilla."""


# ---------------------------------------------------------------------------
# 1. Kulutusprofiili
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MonthUsage:
    year: int
    month: int
    kwh: float


@dataclass(frozen=True)
class Profile:
    """Kulutusprofiili valitulta jaksolta."""

    start: tuple[int, int]
    end: tuple[int, int]
    months: tuple[MonthUsage, ...]
    by_month: dict[int, float]        # keskimääräinen kWh kalenterikuukaudessa (avaimet 1..12)
    shares: dict[int, float]          # osuus keskimääräisestä vuodesta
    annual_kwh: float                 # kuukausikeskiarvojen summa
    total_kwh: float                  # jakson todellinen kokonaiskulutus
    hourly: dict[int, float]          # keskimääräinen kWh vuorokauden tunnissa (0..23)
    peak_month: int                   # kulutetuin kuukausi
    peak_share: float
    low_month: int
    low_share: float
    winter_share: float               # marras-maaliskuu
    summer_share: float               # touko-syyskuu
    style: str                        # sanallinen kausiluonne


def profile(
    readings: list[Reading],
    start: tuple[int, int] | None = None,
    end: tuple[int, int] | None = None,
) -> Profile:
    """Laske kulutusprofiili: kuukausiosuudet, keskimääräinen vuosi ja tuntijakauma."""
    chosen = consumption.filter_period(readings, start, end)
    if not chosen:
        raise AnalysisError("valitulla jaksolla ei ole kulutuslukemia")
    totals = consumption.monthly_totals(chosen)
    months = tuple(MonthUsage(year, month, totals[(year, month)]) for year, month in sorted(totals))

    years_per_month: dict[int, list[float]] = {}
    for usage in months:
        years_per_month.setdefault(usage.month, []).append(usage.kwh)
    by_month = {
        month: sum(values) / len(values) for month, values in sorted(years_per_month.items())
    }
    annual_kwh = sum(by_month.values())
    if annual_kwh <= 0:
        raise AnalysisError("kulutus on nolla valitulla jaksolla")
    shares = {month: kwh / annual_kwh for month, kwh in by_month.items()}

    # Tuntijakauma Suomen oikealla kellonajalla (kesäaika mukana) ja
    # keskimääräisenä tehona: kWh jaettuna niiden tuntien määrällä, joilta
    # kyseisen tunnin lukemia on.
    hourly_kwh: dict[int, float] = {}
    hourly_hours: dict[int, float] = {}
    for reading, seconds in zip(chosen, _durations(chosen)):
        hour = reading.start.astimezone(HELSINKI).hour
        hourly_kwh[hour] = hourly_kwh.get(hour, 0.0) + reading.kwh
        hourly_hours[hour] = hourly_hours.get(hour, 0.0) + seconds / 3600.0
    hourly = {
        hour: hourly_kwh[hour] / hourly_hours[hour] if hourly_hours.get(hour) else 0.0
        for hour in range(24)
    }

    peak = max(shares, key=shares.get)
    low = min(shares, key=shares.get)
    amplitude = 12.0 * shares[peak]              # 1,0 = tasainen vuosi
    if amplitude < 1.3:
        style = "hyvin tasainen vuoden ympäri"
    elif amplitude < 1.8:
        style = "melko kausiluontoinen"
    elif amplitude < 3.0:
        style = "voimakkaasti kausiluontoinen"
    else:
        style = "erittäin kasautunut"
    winter = sum(shares[m] for m in (11, 12, 1, 2, 3) if m in shares)
    summer = sum(shares[m] for m in (5, 6, 7, 8, 9) if m in shares)

    return Profile(
        start=(months[0].year, months[0].month),
        end=(months[-1].year, months[-1].month),
        months=months,
        by_month=by_month,
        shares=shares,
        annual_kwh=annual_kwh,
        total_kwh=sum(usage.kwh for usage in months),
        hourly=hourly,
        peak_month=peak,
        peak_share=shares[peak],
        low_month=low,
        low_share=shares[low],
        winter_share=winter,
        summer_share=summer,
        style=style,
    )


def timing_ratio(readings: list[Reading], shares: dict[int, float]) -> float:
    """Kulutuksen ajoituskerroin tyypillisellä hintamuodolla (1,0 = keskimääräinen).

    Kullekin kaudelle lasketaan tuntijakauma (keskiarvo 1) ja verrataan sitä kauden
    tyypilliseen hintamuotoon; kaudet painotetaan niiden kulutusosuuksilla. Kerrointa
    käytetään vain niille kuukausille, joilta mitattua kulutusvaikutusta ei ole.
    """
    chosen = consumption.filter_period(readings, None, None)
    sums: dict[str, dict[int, float]] = {season: {} for season in SEASONS}
    days: dict[str, set[str]] = {season: set() for season in SEASONS}
    for reading in chosen:
        local = reading.local_start
        for season, season_months in SEASONS.items():
            if local.month not in season_months:
                continue
            bucket = sums[season]
            bucket[local.hour] = bucket.get(local.hour, 0.0) + reading.kwh
            days[season].add(local.date().isoformat())
            break
    total = 0.0
    ratio = 0.0
    for season, season_months in SEASONS.items():
        share = sum(shares.get(month, 0.0) for month in season_months)
        if share <= 0 or not days[season]:
            continue
        days_count = len(days[season])
        shape = [sums[season].get(hour, 0.0) / days_count for hour in range(24)]
        mean = sum(shape) / 24.0
        if mean <= 0:
            continue
        shape = [value / mean for value in shape]
        price = PRICE_SHAPES[season]
        shape_mean = sum(price) / 24.0
        price = [value / shape_mean for value in price]
        season_ratio = sum(a * b for a, b in zip(shape, price)) / 24.0
        ratio += share * season_ratio
        total += share
    return ratio / total if total else 1.0


def resolution_months(
    readings: list[Reading], start: tuple[int, int], end: tuple[int, int]
) -> dict[tuple[int, int], int]:
    """Kuukauden vallitseva mittausväli sekunteina (tunti 3600, vartti 900)."""
    chosen = consumption.filter_period(readings, start, end)
    gaps: dict[tuple[int, int], list[float]] = {}
    for i, reading in enumerate(chosen):
        if i + 1 >= len(chosen):
            continue
        gap = (chosen[i + 1].start - reading.start).total_seconds()
        if gap <= 0 or gap > 86400:
            continue
        gaps.setdefault(reading.month, []).append(gap)
    out: dict[tuple[int, int], int] = {}
    for month, values in gaps.items():
        values.sort()
        out[month] = int(values[len(values) // 2])
    return out


# ---------------------------------------------------------------------------
# 2. Kulutusvaikutus
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MonthPrice:
    """Yhden kuukauden hinnat kulutukselle."""

    year: int
    month: int
    kwh: float
    weighted: float        # kulutuspainotettu keskihinta c/kWh
    simple: float          # kuukauden kaikkien hintarivien keskiarvo c/kWh
    kv: float              # weighted - simple
    ratio: float           # weighted / simple
    coverage: float        # osuus kuukauden tunneista, joille löytyi hinta
    hours: float = 0.0     # tuntihintojen lukumäärä kuukauden tarkastellulla välillä

    @property
    def key(self) -> tuple[int, int]:
        return self.year, self.month


def _durations(readings: list[Reading]) -> list[int]:
    """Kunkin lukeman pituus sekunteina: resoluutiosta, tai seuraavasta lukemasta."""
    lengths: list[int] = []
    for index, reading in enumerate(readings):
        seconds = _resolution_seconds(reading.resolution)
        if seconds is None and index + 1 < len(readings):
            seconds = int((readings[index + 1].start - reading.start).total_seconds())
        if seconds is None and index > 0:
            seconds = int((reading.start - readings[index - 1].start).total_seconds())
        lengths.append(seconds or 3600)
    return lengths


def _resolution_seconds(resolution: str) -> int | None:
    if resolution == "PT15M":
        return 900
    if resolution == "PT1H":
        return 3600
    return None


def _hour_index(prices: dict[tuple[str, int, int], float]) -> dict[tuple[str, int], list[tuple[int, float]]]:
    index: dict[tuple[str, int], list[tuple[int, float]]] = {}
    for (day, hour, minute), price in prices.items():
        index.setdefault((day, hour), []).append((minute, price))
    return index


def _interval_price(index, start_local: dt.datetime, seconds: int) -> float | None:
    """Lukeman hinta: keskiarvo hinnanjaksoista, jotka osuvat lukeman ajalle.

    Tuntilukema saa neljän vartin keskiarvon, varttilukema oman varttinsa hinnan.
    """
    values: list[float] = []
    end = start_local + dt.timedelta(seconds=seconds)
    cursor = start_local
    while cursor < end:
        hour_end = cursor.replace(minute=0, second=0, microsecond=0) + dt.timedelta(hours=1)
        stop = min(hour_end, end)
        low = cursor.minute
        high = 60 if stop.minute == 0 else stop.minute
        for minute, price in index.get((cursor.date().isoformat(), cursor.hour), ()):
            if low <= minute < high:
                values.append(price)
        cursor = stop
    return sum(values) / len(values) if values else None


def month_prices(
    readings: list[Reading],
    prices: dict[tuple[str, int, int], float],
    start: tuple[int, int] | None = None,
    end: tuple[int, int] | None = None,
) -> list[MonthPrice]:
    """Laske kulutusvaikutus kuukausittain: painotettu hinta vs. kuukauden keskiarvo."""
    chosen = consumption.filter_period(readings, start, end)
    if not chosen:
        raise AnalysisError("valitulla jaksolla ei ole kulutuslukemia")
    index = _hour_index(prices)

    buckets: dict[tuple[int, int], dict] = {}
    for reading, seconds in zip(chosen, _durations(chosen)):
        month = reading.month
        day = reading.local_start.date().isoformat()
        bucket = buckets.setdefault(
            month,
            {
                "kwh": 0.0, "sum": 0.0, "priced_kwh": 0.0,
                "seconds": 0, "priced_seconds": 0, "first_day": day, "last_day": day,
            },
        )
        bucket["kwh"] += reading.kwh
        bucket["seconds"] += seconds
        bucket["first_day"] = min(bucket["first_day"], day)
        bucket["last_day"] = max(bucket["last_day"], day)
        price = _interval_price(index, reading.local_start, seconds)
        if price is None:
            continue
        bucket["priced_kwh"] += reading.kwh
        bucket["sum"] += reading.kwh * price
        bucket["priced_seconds"] += seconds

    # kuukauden keskiarvo tuntihinnoista (vartitunnit keskiarvotetaan ensin tunneiksi)
    simple_means: dict[tuple[int, int], list[tuple[str, float]]] = {}
    for (day, _hour), price in spot.hourly(prices).items():
        year, month = int(day[:4]), int(day[5:7])
        simple_means.setdefault((year, month), []).append((day, price))

    out: list[MonthPrice] = []
    for (year, month), bucket in sorted(buckets.items()):
        coverage = bucket["priced_seconds"] / bucket["seconds"] if bucket["seconds"] else 0.0
        if coverage < MIN_COVERAGE or bucket["priced_kwh"] <= 0:
            continue
        rows = simple_means.get((year, month))
        # keskihinta vain niiltä päiviltä, joilta kuukauden kulutuskin on (osittainen kuukausi)
        values = [price for day, price in rows or () if bucket["first_day"] <= day <= bucket["last_day"]]
        if not values:
            continue
        weighted = bucket["sum"] / bucket["priced_kwh"]
        simple = sum(values) / len(values)
        out.append(
            MonthPrice(
                year=year,
                month=month,
                kwh=bucket["kwh"],
                weighted=weighted,
                simple=simple,
                kv=weighted - simple,
                ratio=weighted / simple if simple else 0.0,
                coverage=coverage,
                hours=float(len(values)),
            )
        )
    if not out:
        raise AnalysisError("valitulle jaksolle ei löytynyt sekä kulutusta että hintoja")
    return out


def market_average(months: list[MonthPrice]) -> float:
    """Pörssin keskihinta jaksolla: kaikkien tuntihintojen keskiarvo, ilman kulutuspainoja."""
    hours = sum(m.hours for m in months)
    return sum(m.simple * m.hours for m in months) / hours if hours else 0.0


def seasonal_average(months: list[MonthPrice]) -> float:
    """Kuukausikeskiarvot kulutuksella painotettuina (kausimuoto), c/kWh."""
    kwh = sum(m.kwh for m in months)
    return sum(m.simple * m.kwh for m in months) / kwh if kwh else 0.0


def average_kulutusvaikutus(months: list[MonthPrice]) -> float:
    """Jakson kulutuspainotettu kulutusvaikutus c/kWh."""
    kwh = sum(m.kwh for m in months)
    return sum(m.kv * m.kwh for m in months) / kwh if kwh else 0.0


def kulutusvaikutus_percent(months: list[MonthPrice]) -> float:
    """Kulutusvaikutus prosentteina painotetusta keskihinnasta."""
    kwh = sum(m.kwh for m in months)
    if not kwh:
        return 0.0
    weighted = sum(m.weighted * m.kwh for m in months) / kwh
    return 100.0 * average_kulutusvaikutus(months) / weighted if weighted else 0.0


# ---------------------------------------------------------------------------
# 3. Sopimusten hinnat kulutukselle
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class OfferCost:
    """Yhden sopimuksen hinta valitulla jaksolla."""

    offer: Offer
    kwh: float
    months: int
    energy_c_kwh: float      # energian keskihinta kulutuspainotettuna
    base_fees_eur: float
    total_eur: float


def base_fees(offer: Offer, months: int) -> float:
    """Perusmaksut jaksolle: ilmaiset kuukaudet ensin, sitten normaalihinta."""
    paid_months = max(0, months - offer.free_months)
    return offer.base_fee * paid_months


def energy_price(offer: Offer, month: MonthPrice) -> float | None:
    """Sopimuksen energian hinta kuukaudelle (c/kWh) tai None, jos tuotetta ei hinnoitella."""
    if offer.kind == oomi.KIND_SPOT:
        return month.weighted + offer.price
    if offer.kind == oomi.KIND_HYBRID:
        return offer.price + month.kv
    if offer.kind == oomi.KIND_FIXED:
        return offer.price
    if offer.kind == oomi.KIND_SEASONAL:
        if month.month in WINTER_MONTHS:
            return offer.price
        return month.weighted + (offer.summer_margin or 0.0)
    return None


def price_offers(
    offers: list[Offer],
    months: list[MonthPrice],
    months_in_period: int,
) -> list[OfferCost]:
    """Hinnoittele sopimukset kuukausihintojen päälle, halvin ensin."""
    if not months:
        raise AnalysisError("ei kuukausia, joille sopimuksia voisi hinnoitella")
    kwh_total = sum(m.kwh for m in months)
    out: list[OfferCost] = []
    for offer in offers:
        prices = [(month.kwh, energy_price(offer, month)) for month in months]
        if any(price is None for _kwh, price in prices):
            continue
        energy = sum(kwh * price for kwh, price in prices) / kwh_total
        fees = base_fees(offer, months_in_period)
        out.append(
            OfferCost(
                offer=offer,
                kwh=kwh_total,
                months=months_in_period,
                energy_c_kwh=energy,
                base_fees_eur=fees,
                total_eur=energy * kwh_total / 100.0 + fees,
            )
        )
    out.sort(key=lambda cost: cost.total_eur)
    return out


def spot_reference(months: list[MonthPrice]) -> float:
    """Pörssin kulutuspainotettu keskihinta ilman marginaalia, c/kWh."""
    kwh = sum(m.kwh for m in months)
    return sum(m.weighted * m.kwh for m in months) / kwh if kwh else 0.0


def calendar_months(start: tuple[int, int], end: tuple[int, int]) -> int:
    """Kuukausien lukumäärä välillä [start, end]."""
    return (end[0] - start[0]) * 12 + (end[1] - start[1]) + 1


def parse_month(value: str) -> tuple[int, int]:
    """'2024-01' -> (2024, 1)."""
    try:
        year, month = value.split("-")
        return int(year), int(month)
    except (AttributeError, ValueError) as exc:
        raise AnalysisError(f"kuukausi muodossa VVVV-KK, ei {value!r}") from exc
