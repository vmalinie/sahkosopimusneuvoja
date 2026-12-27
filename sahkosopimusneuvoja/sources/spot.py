"""Sähkön spot-hinnat (Suomen aluehinta, day-ahead).

Lähde: Eleringin julkinen dashboard-API, joka välittää Nord Poolin day-ahead -hinnat.
Arvot ovat EUR/MWh verottomina ja aikaleimat POSIX-sekunteja UTC:nä.

Kaksi asiaa tehdään tässä, jotta muut osat saavat valmista kuluttajahintaa:
  1. aikaleima muunnetaan paikalliselle kellonajalle (UTC+2) ja avaimeksi tulee
     (päivä, tunti, minuutti);
  2. veroton EUR/MWh muunnetaan verolliseksi c/kWh:ksi sen päivän arvonlisäverolla,
     jolle hinta osuu (10 % / 24 % / 25,5 %, ks. config.vat_factor).

Välimuistiin tallennetaan aina veroton EUR/MWh, jotta arvonlisäverosäännön muutos ei
vanhenna tallennettua dataa; muunnos tehdään luettaessa.

Huom: 1.10.2025 alkaen Nord Poolin day-ahead-kauppa siirtyi varttituntiin, joten
aineistossa on sekä tunti- (minuutti 0) että varttituntirivejä (0/15/30/45).
"""

from __future__ import annotations

import csv
import datetime as dt
import json
from pathlib import Path

from ..config import TZ_LOCAL, cache_dir, eur_mwh_to_c_kwh
from ..net import http_get

ELERING_URL = (
    "https://dashboard.elering.ee/api/nps/price"
    "?start={start}T00:00:00.000Z&end={end}T00:00:00.000Z"
)
CACHE_FILE = "spot_prices.csv"
CHUNK_DAYS = 365

PriceKey = tuple[str, int, int]          # (päivä YYYY-MM-DD, tunti, minuutti) paikallista aikaa


class SpotError(RuntimeError):
    """Spot-hintoja ei saatu haettua."""


def fetch_raw(start: dt.date, end: dt.date) -> dict[PriceKey, float]:
    """Hae day-ahead -hinnat väliltä [start, end) verottomina EUR/MWh:ina."""
    if end <= start:
        raise SpotError("loppupäivä on ennen alkupäivää")
    prices: dict[PriceKey, float] = {}
    cursor = start
    while cursor < end:
        chunk_end = min(cursor + dt.timedelta(days=CHUNK_DAYS), end)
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
            prices[(local.date().isoformat(), local.hour, local.minute)] = price
        cursor = chunk_end
    if not prices:
        raise SpotError("Elering: tyhjä hintasarja")
    return prices


def to_c_kwh(raw: dict[PriceKey, float]) -> dict[PriceKey, float]:
    """Veroton EUR/MWh -> verollinen c/kWh päivän arvonlisäverolla."""
    return {
        key: eur_mwh_to_c_kwh(price, dt.date.fromisoformat(key[0]))
        for key, price in raw.items()
    }


def fetch_prices(start: dt.date, end: dt.date) -> dict[PriceKey, float]:
    """Hae day-ahead -hinnat väliltä [start, end) -> {(päivä, tunti, minuutti): c/kWh}."""
    return to_c_kwh(fetch_raw(start, end))


def _cache_path(path: str | Path | None = None) -> Path:
    return Path(path) if path else cache_dir() / CACHE_FILE


def load_cache(path: str | Path | None = None) -> dict[PriceKey, float]:
    """Lue välimuistin hintasarja verollisina c/kWh-arvoina."""
    target = _cache_path(path)
    if not target.exists():
        return {}
    raw: dict[PriceKey, float] = {}
    with target.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            try:
                raw[(row["date"], int(row["hour"]), int(row["minute"]))] = float(row["eur_mwh"])
            except (KeyError, TypeError, ValueError):
                continue
    return to_c_kwh(raw)


def save_cache(raw: dict[PriceKey, float], path: str | Path | None = None) -> None:
    """Kirjoita verottomat EUR/MWh-hinnat välimuistiin (atomisesti)."""
    target = _cache_path(path)
    temporary = target.with_suffix(".tmp")
    with temporary.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["date", "hour", "minute", "eur_mwh"])
        for key in sorted(raw):
            writer.writerow([key[0], key[1], key[2], f"{raw[key]:.2f}"])
    temporary.replace(target)


def refresh(
    start: dt.date,
    end: dt.date | None = None,
    path: str | Path | None = None,
) -> tuple[dict[PriceKey, float], str | None]:
    """Hae [start, end) ja yhdistä välimuistiin.

    Palauttaa (hinnat c/kWh:na, varoitus). Jos verkko pettää ja välimuistissa on dataa,
    palautetaan välimuisti ja varoitus; muuten nostetaan SpotError.
    """
    end = end or dt.date.today()
    cached_path = _cache_path(path)
    raw: dict[PriceKey, float] = {}
    if cached_path.exists():
        with cached_path.open(newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                try:
                    raw[(row["date"], int(row["hour"]), int(row["minute"]))] = float(row["eur_mwh"])
                except (KeyError, TypeError, ValueError):
                    continue
    try:
        raw.update(fetch_raw(start, end))
    except SpotError as exc:
        if raw:
            return to_c_kwh(raw), f"spot-hintoja ei voitu päivittää ({exc}); käytetään välimuistia"
        raise
    save_cache(raw, path)
    return to_c_kwh(raw), None


def ensure(
    start: dt.date,
    end: dt.date,
    path: str | Path | None = None,
) -> tuple[dict[PriceKey, float], str | None]:
    """Varmista, että välimuisti kattaa päivät [start, end); hae puuttuvat."""
    cached = load_cache(path)
    days = {key[0] for key in cached}
    needed = {
        (start + dt.timedelta(days=offset)).isoformat()
        for offset in range((end - start).days)
    }
    if needed and needed <= days:
        return cached, None
    return refresh(start, end, path)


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
