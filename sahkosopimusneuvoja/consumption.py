"""Kulutustiedoston luku: Fingrid Datahubin CSV-vienti.

Vienti on puolipisteellä eroteltu UTF-8-tiedosto (BOM mahdollinen), desimaalipilkku,
aikaleimat UTC:nä muodossa 2022-07-03T21:00:00Z. Tiedostossa voi olla sekä tunti- että
varttituntirivejä (PT1H / PT15M), ja laatu-sarakkeessa voi olla ERROR- tai EST-rivejä.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
from dataclasses import dataclass
from pathlib import Path

from .config import TZ_LOCAL

# Sarakenimet, joilla Datahubin vienti on nähty (suomeksi ja englanniksi).
TIME_COLUMNS = ("Alkuaika", "StartTime", "Start time", "Aika")
VALUE_COLUMNS = ("Määrä", "Quantity", "Amount", "Kulutus")
QUALITY_COLUMN = "Laatu"
RESOLUTION_COLUMN = "Resoluutio"


@dataclass(frozen=True)
class Reading:
    """Yksi mittarilukema: alkuaika UTC:nä ja energia kWh:na."""

    start: dt.datetime
    kwh: float
    resolution: str = ""

    @property
    def local_start(self) -> dt.datetime:
        return self.start.astimezone(TZ_LOCAL)

    @property
    def month(self) -> tuple[int, int]:
        local = self.local_start
        return local.year, local.month


class ConsumptionError(ValueError):
    """Kulutustiedostoa ei voitu lukea."""


def _column_index(names: list[str], candidates: tuple[str, ...], path: Path) -> int:
    for candidate in candidates:
        if candidate in names:
            return names.index(candidate)
    raise ConsumptionError(f"{path}: saraketta {candidates} ei löytynyt; sarakkeet: {names}")


def parse_text(text: str, name: str = "tiedosto") -> list[Reading]:
    """Lue Datahubin CSV-vienti tekstinä -> lukemat aikajärjestyksessä.

    Ohittaa rivit, joiden laatu on ERROR tai joiden aika tai määrä ei ole luettavissa.
    EST-rivit (arvioitu lukema) kelpuutetaan — ne ovat kulutusdataa siinä missä muutkin.
    """
    reader = csv.reader(io.StringIO(text.lstrip("\ufeff")), delimiter=";")
    try:
        header = [h.strip() for h in next(reader)]
    except StopIteration as exc:
        raise ConsumptionError(f"{name}: tiedosto on tyhjä") from exc

    source = Path(name)
    i_time = _column_index(header, TIME_COLUMNS, source)
    i_value = _column_index(header, VALUE_COLUMNS, source)
    i_quality = header.index(QUALITY_COLUMN) if QUALITY_COLUMN in header else None
    i_res = header.index(RESOLUTION_COLUMN) if RESOLUTION_COLUMN in header else None
    needed = max(i_time, i_value)

    readings: list[Reading] = []
    for row in reader:
        if len(row) <= needed:
            continue
        if i_quality is not None and row[i_quality].strip().upper() == "ERROR":
            continue
        try:
            kwh = float(row[i_value].replace("\xa0", "").replace(" ", "").replace(",", "."))
            start = dt.datetime.fromisoformat(row[i_time].strip().replace("Z", "+00:00"))
        except ValueError:
            continue
        if start.tzinfo is None:
            start = start.replace(tzinfo=dt.timezone.utc)
        resolution = row[i_res].strip() if i_res is not None and len(row) > i_res else ""
        readings.append(Reading(start=start, kwh=kwh, resolution=resolution))

    if not readings:
        raise ConsumptionError(f"{name}: yhtään luettavaa lukemaa ei löytynyt")
    readings.sort(key=lambda r: r.start)
    return readings


def parse_export(path: str | Path) -> list[Reading]:
    """Lue Datahubin CSV-vienti tiedostosta."""
    path = Path(path)
    return parse_text(path.read_text(encoding="utf-8-sig"), name=str(path))


def filter_period(
    readings: list[Reading],
    start: tuple[int, int] | None = None,
    end: tuple[int, int] | None = None,
) -> list[Reading]:
    """Rajaa lukemat kuukausiin (vuosi, kuukausi) paikallisen ajan mukaan, molemmat mukaan lukien."""
    out = []
    for r in readings:
        month = r.month
        if start is not None and month < start:
            continue
        if end is not None and month > end:
            continue
        out.append(r)
    return out


def monthly_totals(readings: list[Reading]) -> dict[tuple[int, int], float]:
    """Kuukausisummat: {(vuosi, kuukausi): kWh}."""
    totals: dict[tuple[int, int], float] = {}
    for r in readings:
        totals[r.month] = totals.get(r.month, 0.0) + r.kwh
    return totals


def resolution_switch(readings: list[Reading]) -> tuple[dt.datetime, int, int] | None:
    """Etsi kohta, jossa mittausväli vaihtuu (esim. PT1H -> PT15M).

    Palauttaa (ensimmäisen uuden välin alkuaika UTC:nä, väli ennen sekunteina, väli
    jälkeen sekunteina) tai None, jos tiedostossa on yksi resoluutio.
    """
    if len(readings) < 3:
        return None
    gaps = [(b.start - a.start).total_seconds() for a, b in zip(readings, readings[1:])]
    first = gaps[0]
    for i, gap in enumerate(gaps):
        if gap != first and gap > 0:
            # Uuden mittausvälin pitää kestää useampi peräkkäinen rivi, jotta yksittäinen
            # aukko datassa ei näytä resoluution vaihdokselta.
            window = gaps[i : i + 24]
            if window.count(gap) >= max(1, len(window) // 2):
                return readings[i].start, int(first), int(gap)
    return None
