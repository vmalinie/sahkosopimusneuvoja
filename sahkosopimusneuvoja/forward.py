"""Mitä futuurimarkkina tarkoittaa sinun kulutuksellesi (§2).

Kolme lukua:

    A    markkinan keskihinta: käyrän kuukausihintojen yksinkertainen keskiarvo
    W    sinun kuukautesi: kuukauden hinta painotettuna sen kalenterikuukauden
         keskikulutuksella (kausimuoto), mutta ilman vuorokauden sisäistä ajoitusta
    W_t  sinun ajoituksesi: sama, ja lisäksi joka kuukauden hintaan kerrotaan
         kyseisen kalenterikuukauden suhteellisella kulutusvaikutuksella (1 + kv)

    W - A       kausimuodon arvo: kulutatko kalliina vai halpoina kuukausina
    W_t - W     ajoituksen arvo: kulutatko kuukauden sisällä halpoina vai kalliina tunteina
    W_t         keskihinta, jonka markkina pyytää sinun kulutuksestasi (ilman marginaalia)
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from . import analysis
from .analysis import MonthPrice, Profile
from .config import from_month_index, month_index
from .sources.futures import HORIZON_MONTHS, ForwardCurve

WINTER_MONTHS = (11, 12, 1, 2, 3)


class ForwardError(analysis.AnalysisError):
    """Futuurikäyrä ei riitä tai puuttuu."""


@dataclass(frozen=True)
class ForwardMonth:
    """Yksi horisontin kuukausi."""

    year: int
    month: int
    price: float          # forward-hinta c/kWh (ALV mukana)
    kind: str             # "month" | "quarter" | "year"
    kwh: float            # keskimääräinen kulutus tässä kalenterikuukaudessa
    relative: float       # suhteellinen kulutusvaikutus, esim. -0.08

    @property
    def key(self) -> str:
        return f"{self.year:04d}-{self.month:02d}"

    @property
    def price_with_timing(self) -> float:
        return self.price * (1.0 + self.relative)


@dataclass(frozen=True)
class ForwardResult:
    as_of: dt.date
    months: tuple[ForwardMonth, ...]
    unweighted: float
    weighted: float
    with_timing: float
    observations: dict[int, int]     # montako mitattua kuukautta per kalenterikuukausi

    @property
    def start(self) -> tuple[int, int]:
        return self.months[0].year, self.months[0].month

    @property
    def end(self) -> tuple[int, int]:
        return self.months[-1].year, self.months[-1].month

    @property
    def seasonality(self) -> float:
        return self.weighted - self.unweighted

    @property
    def timing(self) -> float:
        return self.with_timing - self.weighted


def relative_by_month(months: list[MonthPrice]) -> tuple[dict[int, float], dict[int, int]]:
    """Suhteellinen kulutusvaikutus kalenterikuukausittain: keskiarvo kuukauden ratioista.

    Tammikuun luku on kaikkien mitattujen tammikuiden (ratio - 1) keskiarvo, jne.
    """
    buckets: dict[int, list[float]] = {}
    for month in months:
        buckets.setdefault(month.month, []).append(month.ratio - 1.0)
    relative = {month: sum(values) / len(values) for month, values in buckets.items()}
    observations = {month: len(values) for month, values in buckets.items()}
    return relative, observations


def _first_month(prof: Profile, curve: ForwardCurve) -> tuple[int, int]:
    """Horisontin ensimmäinen kuukausi: kulutusjakson jälkeen, mutta ei ennen käyrää."""
    curve_first = min(tuple(int(part) for part in key.split("-")) for key in curve.prices)
    after_profile = month_index(*prof.end) + 1
    first = max(after_profile, month_index(*curve_first))
    furthest = max(month_index(*(int(part) for part in key.split("-"))) for key in curve.prices)
    if first > furthest:
        raise ForwardError(
            f"futuurikäyrä päättyy {max(curve.prices)} eikä kata jakson jälkeistä aikaa"
        )
    return from_month_index(first)


def implied_price(
    prof: Profile,
    priced_months: list[MonthPrice],
    curve: ForwardCurve,
    horizon: int = HORIZON_MONTHS,
) -> ForwardResult:
    """Laske futures-markkinan hinta valitun kulutusprofiilin päälle."""
    relative, observations = relative_by_month(priced_months)
    start = _first_month(prof, curve)
    index = month_index(*start)

    rows: list[ForwardMonth] = []
    for offset in range(horizon):
        year, month = from_month_index(index + offset)
        key = f"{year:04d}-{month:02d}"
        if key not in curve.prices:
            break
        price, kind = curve.prices[key]
        rows.append(
            ForwardMonth(
                year=year,
                month=month,
                price=price,
                kind=kind,
                kwh=prof.by_month.get(month, 0.0),
                relative=relative.get(month, 0.0),
            )
        )
    if not rows:
        raise ForwardError(f"futuurikäyrä ei kata kuukautta {start[0]}-{start[1]:02d}")

    kwh = sum(row.kwh for row in rows)
    if kwh <= 0:
        raise ForwardError("kulutusprofiilissa ei ole kulutusta horisontin kuukausille")
    unweighted = sum(row.price for row in rows) / len(rows)
    weighted = sum(row.price * row.kwh for row in rows) / kwh
    with_timing = sum(row.price_with_timing * row.kwh for row in rows) / kwh

    return ForwardResult(
        as_of=curve.as_of,
        months=tuple(rows),
        unweighted=unweighted,
        weighted=weighted,
        with_timing=with_timing,
        observations=observations,
    )
