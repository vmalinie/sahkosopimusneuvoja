"""Sähkön spot-hinnat (Suomen aluehinta, day-ahead).

Lähde: Eleringin julkinen dashboard-API, joka välittää Nord Poolin day-ahead -hinnat.
Arvot ovat EUR/MWh verottomina ja aikaleimat POSIX-sekunteja UTC:nä. Tässä ne
muunnetaan verollisiksi c/kWh:ksi paikalliselle kellonajalle (UTC+2).

Huom: 1.10.2025 alkaen Nord Poolin day-ahead-kauppa siirtyi varttituntiin, joten
aineistossa on sekä tunti- (minuutti 0) että varttituntirivejä (0/15/30/45).
"""

from __future__ import annotations

import csv
import datetime as dt
import json
from pathlib import Path

from ..config import cache_dir, eur_mwh_to_c_kwh, TZ_LOCAL
from ..net import http_get

ELERING_URL = (
    "https://dashboard.elering.ee/api/nps/price"
    "?start={start}T00:00:00.000Z&end={end}T00:00:00.000Z"
)
CACHE_FILE = "spot_prices.csv"

PriceKey = tuple[str, int, int]          # (päivä YYYY-MM-DD, tunti, minuutti) paikallista aikaa


class SpotError(RuntimeError):
    """Spot-hintoja ei saatu haettua."""


def fetch_prices(start: dt.date, end: dt.date) -> dict[PriceKey, float]:
    """Hae day-ahead -hinnat väliltä [start, end) -> {(päivä, tunti, minuutti): c/kWh}."""
    if end <= start:
        raise SpotError("loppupäivä on ennen alkupäivää")
    prices: dict[PriceKey, float] = {}
    cursor = start
    while cursor < end:
        chunk_end = min(cursor + dt.timedelta(days=365), end)
        url = ELERING_URL.format(start=cursor.isoformat(), end=chunk_end.isoformat())
        try:
            document = json.loads(http_get(url, timeout=120))
        except (ValueError, json.JSONDecodeError) as exc:
            raise SpotError(f"Elering: vastaus ei ole JSONia ({exc})") from exc
        except RuntimeError as exc:
            raise SpotError(f"Elering: {exc}") from exc
        rows = (document.get("data") or {}).get("fi") or []
        if not rows:
            raise SpotError("Elering: vastauksessa ei ole Suomen hintoja")
        for row in rows:
            try:
                moment = dt.datetime.fromtimestamp(int(row["timestamp"]), dt.timezone.utc)
                price = float(row["price"])
            except (KeyError, TypeError, ValueError):
                continue
            local = moment.astimezone(TZ_LOCAL)
            prices[(local.date().isoformat(), local.hour, local.minute)] = eur_mwh_to_c_kwh(
                price, local.date()
            )
        cursor = chunk_end
    if not prices:
        raise SpotError("Elering: tyhjä hintasarja")
    return prices


def _cache_path(path: str | Path | None = None) -> Path:
    return Path(path) if path else cache_dir() / CACHE_FILE


def load_cache(path: str | Path | None = None) -> dict[PriceKey, float]:
    """Lue välimuistissa oleva hintasarja."""
    target = _cache_path(path)
    if not target.exists():
        return {}
    prices: dict[PriceKey, float] = {}
    with target.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            try:
                prices[(row["date"], int(row["hour"]), int(row["minute"]))] = float(row["c_kwh"])
            except (KeyError, TypeError, ValueError):
                continue
    return prices


def save_cache(prices: dict[PriceKey, float], path: str | Path | None = None) -> None:
    """Kirjoita hintasarja välimuistiin (atomisesti)."""
    target = _cache_path(path)
    temporary = target.with_suffix(".tmp")
    with temporary.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["date", "hour", "minute", "c_kwh"])
        for key in sorted(prices):
            writer.writerow([key[0], key[1], key[2], f"{prices[key]:.4f}"])
    temporary.replace(target)


def refresh(
    start: dt.date,
    end: dt.date | None = None,
    path: str | Path | None = None,
) -> tuple[dict[PriceKey, float], str | None]:
    """Hae [start, end) ja yhdistä välimuistiin.

    Palauttaa (hinnat, varoitus). Jos verkko pettää ja välimuistissa on dataa, palautetaan
    välimuisti ja varoitus; muuten nostetaan SpotError.
    """
    end = end or dt.date.today()
    try:
        fetched = fetch_prices(start, end)
    except SpotError as exc:
        cached = load_cache(path)
        if cached:
            return cached, f"spot-hintoja ei voitu päivittää ({exc}); käytetään välimuistia"
        raise
    merged = load_cache(path)
    merged.update(fetched)
    save_cache(merged, path)
    return merged, None


def hourly(prices: dict[PriceKey, float]) -> dict[tuple[str, int], float]:
    """Tuntikeskiarvot: {(päivä, tunti): c/kWh}. Varttitunnit keskiarvotetaan tunneiksi."""
    sums: dict[tuple[str, int], list[float]] = {}
    for (day, hour, _minute), price in prices.items():
        acc = sums.setdefault((day, hour), [0.0, 0])
        acc[0] += price
        acc[1] += 1
    return {key: total / count for key, (total, count) in sums.items() if count}


def monthly_means(prices: dict[PriceKey, float]) -> dict[str, float]:
    """Kuukausikeskihinnat: {YYYY-MM: c/kWh} kaikista kuukauden hintariveistä."""
    sums: dict[str, list[float]] = {}
    for (day, _hour, _minute), price in prices.items():
        acc = sums.setdefault(day[:7], [0.0, 0])
        acc[0] += price
        acc[1] += 1
    return {month: total / count for month, (total, count) in sums.items() if count}
