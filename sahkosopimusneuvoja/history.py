"""Sama päätös menneisyydessä (§6): mitä kukin valinta olisi maksanut.

Jokaiselle menneelle päätöshetkelle lasketaan, mitä pörssisopimus, hybridi ja kiinteä
sopimus olisivat maksaneet sitä seuranneina kuukausina:

    pörssi   kuukauden toteutunut pörssikeskihinta + marginaali + mitattu kulutusvaikutus
    hybridi  päätöshetken 2 vuoden kiinteä hinta - 0,8 c/kWh + mitattu kulutusvaikutus
    kiinteä  päätöshetken 2 vuoden kiinteä hinta

Kiinteä hinta on Energiaviraston hintatilaston 2 vuoden määräaikaisten sopimusten
keskihinta kulutusluokassa, joka lähinnä vastaa käyttäjän vuosikulutusta. Hybridin
alennus 0,8 c/kWh on Oomin tapa hinnoitella Jousto 24 kk Kiinteä 24 kk:n alle.
Perusmaksuja ei lasketa (ne ovat kaikilla samansuuruiset).
"""

from __future__ import annotations

from dataclasses import dataclass

from .analysis import MonthPrice
from .config import from_month_index, month_index
from .sources.fixed_offers import CLASS_CONSUMPTION_KWH

HYBRID_DISCOUNT = 0.8            # c/kWh, Oomi Jousto 24 kk vs Kiinteä 24 kk
CONTRACT_TYPE = "2v määräaikainen"
LOOKBACK_MAX = 48                # neljännesvuosittaisten rivien alku: 48 kk taakse
QUARTERLY_UNTIL = 12             # ... ja loppu: 12 kk taakse
MONTHLY_FROM = 11                # kuukausittaisten rivien alku: 11 kk taakse
MAX_MONTHS = 24


@dataclass(frozen=True)
class VintageRow:
    """Yhden päätöshetken tulos."""

    start: str
    fixed_price: float
    months: int
    spot_eur: float
    hybrid_eur: float
    fixed_eur: float

    @property
    def winner(self) -> str:
        costs = (("spot", self.spot_eur), ("hybrid", self.hybrid_eur), ("fixed", self.fixed_eur))
        return min(costs, key=lambda pair: pair[1])[0]

    @property
    def hybrid_gain(self) -> float:
        """Hybridin etu pörssiin nähden: positiivinen = hybridi halvempi."""
        return self.spot_eur - self.hybrid_eur


def class_for(annual_kwh: float) -> str:
    """Lähin Energiaviraston kulutusluokka vuosikulutukselle."""
    return min(CLASS_CONSUMPTION_KWH, key=lambda name: abs(CLASS_CONSUMPTION_KWH[name] - annual_kwh))


def fixed_price_at(
    history: dict[str, dict[tuple[str, str], float]], start: str, klass: str
) -> float | None:
    """Ensimmäinen 2 vuoden kiinteä hinta päätöshetkestä eteenpäin."""
    for month in sorted(history):
        if month >= start and (CONTRACT_TYPE, klass) in history[month]:
            return history[month][(CONTRACT_TYPE, klass)]
    return None


def _row(
    key: tuple[int, int],
    months_by_key: dict[tuple[int, int], MonthPrice],
    fixed_price: float,
    margin: float,
    kv_fallback,
) -> VintageRow | None:
    planned = []
    index = month_index(*key)
    for offset in range(MAX_MONTHS):
        month = from_month_index(index + offset)
        if month in months_by_key:
            planned.append(months_by_key[month])
    if not planned:
        return None

    spot = hybrid = fixed = 0.0
    for month in planned:
        kv = month.kv if month.coverage > 0 else kv_fallback(month.simple)
        spot += (month.simple + margin + kv) * month.kwh / 100.0
        hybrid += (fixed_price - HYBRID_DISCOUNT + kv) * month.kwh / 100.0
        fixed += fixed_price * month.kwh / 100.0
    return VintageRow(
        start=f"{key[0]:04d}-{key[1]:02d}",
        fixed_price=fixed_price,
        months=len(planned),
        spot_eur=spot,
        hybrid_eur=hybrid,
        fixed_eur=fixed,
    )


def vintages(
    months: list[MonthPrice],
    history: dict[str, dict[tuple[str, str], float]],
    annual_kwh: float,
    spot_margin: float,
    kv_fallback,
) -> dict:
    """Laske neljännesvuosittaiset ja kuukausittaiset päätöshetket."""
    if not months:
        return {"quarterly": [], "monthly": [], "class": None}
    klass = class_for(annual_kwh)
    months_by_key = {month.key: month for month in months}
    order = sorted(months_by_key)
    last = order[-1]
    last_index = month_index(*last)

    def rows_at(key: tuple[int, int]) -> VintageRow | None:
        if key not in months_by_key:
            return None
        fixed_price = fixed_price_at(history, f"{key[0]:04d}-{key[1]:02d}", klass)
        if fixed_price is None:
            return None
        return _row(key, months_by_key, fixed_price, spot_margin, kv_fallback)

    quarterly: list[VintageRow] = []
    start_index = last_index - LOOKBACK_MAX
    while from_month_index(start_index)[1] % 3 != 1:        # vuosineljänneksen alkuun
        start_index += 1
    index = start_index
    while index <= last_index - QUARTERLY_UNTIL:
        row = rows_at(from_month_index(index))
        if row:
            quarterly.append(row)
        index += 3

    monthly: list[VintageRow] = []
    seen = {row.start for row in quarterly}
    for index in range(last_index - MONTHLY_FROM, last_index + 1):
        row = rows_at(from_month_index(index))
        if row and row.start not in seen:
            monthly.append(row)

    return {"quarterly": quarterly, "monthly": monthly, "class": klass}
