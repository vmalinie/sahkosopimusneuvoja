"""Tarjoukset hinnoiteltuna futuurikäyrälle (§4) ja suositus (§7).

Energian hinta kuukaudelle k, kun kuukauden forward-hinta on p_k ja kulutuksen
suhteellinen ajoituskerroin r_k (kuten §3:ssa). Kulutusvaikutus on euroina
p_k x r_k, joten se lisätään sellaisenaan, ei kerrota sopimuksen hintaa:

    pörssi     p_k x (1 + r_k) + marginaali
    hybridi    kiinteä hinta + p_k x r_k
    kiinteä    kiinteä hinta                    (ei kulutusvaikutusta)
    kausi      talvella kiinteä hinta, muuten p_k x (1 + r_k) + kesämarginaali

Suosituksen hajontaluvut tulevat Monte Carlosta: pörssisopimuksen toteutuva keskihinta
arvotaan lognormaalista jakaumasta, jonka keskiarvo on forward-käyrän mukainen ja jonka
hajonta on toteuneista kuukausihintojen muutoksista mitattu vuosivaihtelu.
"""

from __future__ import annotations

import math
import random
import re
from dataclasses import dataclass

from . import analysis
from .forward import ForwardResult
from .sources import oomi
from .sources.oomi import Offer

HORIZON_MONTHS = 24
MIN_MONTHS = 12                  # lyhyemmälle ajalle ei hinnoitella
N_DRAWS = 40_000
SEED = 7
FLOOR_C_KWH = 3.0                # alin mahdollinen 1-2 vuoden kansallinen keskihinta
SIGMA = 0.45                     # vuosivaihtelu: toteutunut 2021-26 oli n. 0,67, mutta
                                 # otos on yhden kriisin ja sen purkautumisen hallitsema


@dataclass(frozen=True)
class HorizonCost:
    """Yhden sopimuksen hinta futuurihorisontilla."""

    offer: Offer
    months: int
    kwh: float
    effective_c_kwh: float          # energian keskihinta kulutuspainotettuna
    base_fees_eur: float
    total_eur: float
    vs_spot_eur: float | None       # ero pörssisopimukseen, negatiivinen = halvempi
    breakeven_spot: float | None    # keskimääräinen pörssihinta, jolla tämä voittaa
    risk: dict | None               # Monte Carlon tappio- ja voitto-osuudet


def term_months(offer: Offer, horizon: int = HORIZON_MONTHS) -> int:
    """Sopimuskauden pituus kuukausina tuotteen nimestä (esim. '24 kk'), else horisontti."""
    match = re.search(r"(\d+)\s*kk", offer.name)
    return min(horizon, int(match.group(1))) if match else horizon


def month_price(offer: Offer, row) -> float | None:
    """Sopimuksen energian hinta yhdelle horisontin kuukaudelle (c/kWh)."""
    if offer.kind == oomi.KIND_SPOT:
        return row.price * (1.0 + row.relative) + offer.price
    if offer.kind == oomi.KIND_HYBRID:
        return offer.price + row.price * row.relative
    if offer.kind == oomi.KIND_FIXED:
        return offer.price
    if offer.kind == oomi.KIND_SEASONAL:
        if row.month in analysis.WINTER_MONTHS:
            return offer.price
        return row.price * (1.0 + row.relative) + (offer.summer_margin or 0.0)
    return None


def _energy(cost_rows: list[tuple[float, float]]) -> float:
    """Kulutuspainotettu keskihinta listasta (kwh, hinta)."""
    kwh = sum(k for k, _ in cost_rows)
    return sum(k * price for k, price in cost_rows) / kwh if kwh else 0.0


def _break_even(total_eur: float, months: int, spot_fees: float, margin: float,
                rows: list, extra_feeds=None) -> float | None:
    """Keskimääräinen pörssihinta (c/kWh), jolla pörssisopimus maksaa saman.

    Pörssin kuukausihinnat skaalataan kertoimella, joka nostaa kulutuspainotetun
    keskihinnan kysytylle tasolle; muu osa (marginaali, ajoitus) pysyy ennallaan.
    """
    base = _energy([(row.kwh, row.price) for row in rows])
    if base <= 0:
        return None
    kwh = sum(row.kwh for row in rows)
    if kwh <= 0:
        return None

    def spot_total(level: float) -> float:
        scale = level / base
        energy = _energy(
            [(row.kwh, row.price * scale * (1.0 + row.relative) + margin) for row in rows]
        )
        return energy * kwh / 100.0 + spot_fees

    low, high = 0.0, 100.0
    if spot_total(low) > total_eur or spot_total(high) < total_eur:
        return None
    for _ in range(50):
        mid = (low + high) / 2
        if spot_total(mid) < total_eur:
            low = mid
        else:
            high = mid
    return (low + high) / 2


_LOGN_CACHE: dict[tuple[float, float, float], list[float]] = {}


def lognormal(mean: float, sigma_y: float, years: float, n: int = N_DRAWS,
              seed: int = SEED) -> list[float]:
    """Keskiarvoltaan `mean` oleva lognormaali jakauma, alarajalla FLOOR_C_KWH.

    Jakauma muodostetaan kertomalla vakiomuotoisia satunnaislukuja skaalalla ja
    korjaamalla skaalaa, jotta alaraja ei nosta keskiarvoa. Sama (keskiarvo, hajonta,
    pituus) antaa aina saman jakauman, joten sopimukset ovat vertailukelpoisia.
    """
    key = (round(mean, 4), round(sigma_y, 4), round(years, 4))
    if key in _LOGN_CACHE:
        return _LOGN_CACHE[key]
    sig = sigma_y * math.sqrt(years)
    rnd = random.Random(seed)
    base = [math.exp(sig * rnd.gauss(0.0, 1.0) - sig * sig / 2.0) for _ in range(n)]

    def mean_for(k: float) -> float:
        scale = mean * math.exp(-k)
        return sum(max(FLOOR_C_KWH, scale * e) for e in base) / n

    low, high = -4.0, 4.0
    for _ in range(45):
        mid = (low + high) / 2
        if mean_for(mid) > mean:
            low = mid
        else:
            high = mid
    scale = mean * math.exp(-(low + high) / 2)
    draws = [max(FLOOR_C_KWH, scale * e) for e in base]
    _LOGN_CACHE[key] = draws
    return draws


def _risk(cost: HorizonCost, rows: list, spot: HorizonCost, spot_margin: float,
          sigma: float) -> dict:
    """Kuinka usein sopimus voittaa pörssin, kun pörssin hintataso arvotaan."""
    weights = sum(row.kwh for row in rows)
    if weights <= 0 or cost.kwh <= 0:
        return {}
    mean_price = _energy([(row.kwh, row.price) for row in rows])
    years = len(rows) / 12.0
    draws = lognormal(mean_price, sigma, years)
    blended = (spot.effective_c_kwh / (mean_price + spot_margin)
               if mean_price + spot_margin else 1.0)
    deltas = sorted(
        ((price + spot_margin) * blended * weights / 100.0 + spot.base_fees_eur) - cost.total_eur
        for price in draws
    )
    n = len(deltas)

    def quantile(fraction: float) -> float:
        return deltas[min(n - 1, max(0, int(fraction * n)))]

    tail = max(1, n // 20)
    return {
        "p_better": sum(1 for delta in deltas if delta > 0) / n,
        "bad": quantile(0.10),
        "median": quantile(0.50),
        "good": quantile(0.90),
        "worst5": sum(deltas[:tail]) / tail,
        "best5": sum(deltas[-tail:]) / tail,
    }


def price_offers(
    offers: list[Offer],
    horizon: ForwardResult,
    sigma: float = SIGMA,
) -> list[HorizonCost]:
    """Hinnoittele sopimukset futuurihorisontilla, halvin ensin."""
    rows = horizon.months
    if not rows:
        raise analysis.AnalysisError("futuurihorisontti on tyhjä")

    spot_offer = next((offer for offer in offers if offer.kind == oomi.KIND_SPOT), None)
    spot_margin = spot_offer.price if spot_offer else 0.0

    def price_one(offer: Offer) -> HorizonCost | None:
        term = term_months(offer, len(rows))
        chosen = rows[:term]
        if len(chosen) < min(MIN_MONTHS, len(rows)):
            return None
        prices = [(row.kwh, month_price(offer, row)) for row in chosen]
        if any(price is None for _kwh, price in prices):
            return None
        effective = _energy(prices)
        kwh = sum(row.kwh for row in chosen)
        fees = analysis.base_fees(offer, len(chosen))
        total = effective * kwh / 100.0 + fees
        return HorizonCost(
            offer=offer,
            months=len(chosen),
            kwh=kwh,
            effective_c_kwh=effective,
            base_fees_eur=fees,
            total_eur=total,
            vs_spot_eur=None,
            breakeven_spot=None,
            risk=None,
        )

    costs = [cost for cost in (price_one(offer) for offer in offers) if cost is not None]
    if not costs:
        return []
    def spot_total(chosen: list) -> float:
        """Pörssisopimuksen kokonaiskustannus samoilla kuukausilla."""
        if spot_offer is None:
            return 0.0
        prices = [(row.kwh, month_price(spot_offer, row)) for row in chosen]
        kwh = sum(row.kwh for row in chosen)
        return _energy(prices) * kwh / 100.0 + analysis.base_fees(spot_offer, len(chosen))

    out: list[HorizonCost] = []
    for cost in costs:
        term = cost.months
        chosen = rows[:term]
        reference = spot_total(chosen)
        vs_spot = None if cost.offer.kind == oomi.KIND_SPOT else cost.total_eur - reference
        spot_fees = analysis.base_fees(spot_offer, term) if spot_offer else 0.0
        spot_cost = HorizonCost(
            offer=spot_offer,
            months=term,
            kwh=cost.kwh,
            effective_c_kwh=_energy(
                [(row.kwh, month_price(spot_offer, row)) for row in chosen]
            ) if spot_offer else 0.0,
            base_fees_eur=spot_fees,
            total_eur=reference,
            vs_spot_eur=None,
            breakeven_spot=None,
            risk=None,
        ) if spot_offer else None
        breakeven = None
        risk = None
        if cost.offer.kind != oomi.KIND_SPOT and spot_cost is not None:
            breakeven = _break_even(cost.total_eur, term, spot_fees, spot_margin, chosen)
            risk = _risk(cost, chosen, spot_cost, spot_margin, sigma)
        out.append(
            HorizonCost(
                offer=cost.offer,
                months=term,
                kwh=cost.kwh,
                effective_c_kwh=cost.effective_c_kwh,
                base_fees_eur=cost.base_fees_eur,
                total_eur=cost.total_eur,
                vs_spot_eur=vs_spot,
                breakeven_spot=breakeven,
                risk=risk,
            )
        )
    out.sort(key=lambda cost: cost.vs_spot_eur if cost.vs_spot_eur is not None else 0.0)
    return out


def recommend(costs: list[HorizonCost]) -> dict:
    """Suositus halvimmasta sopimuksesta pörssiin verrattuna."""
    if not costs:
        return {"winner": None, "winning": False}
    spot = next((cost for cost in costs if cost.offer.kind == oomi.KIND_SPOT), None)
    ranked = sorted(costs, key=lambda cost: cost.vs_spot_eur if cost.vs_spot_eur is not None else 0.0)
    winner = ranked[0]
    stay = spot is not None and winner is spot
    return {
        "winner": None if stay else winner.offer.name,
        "winning": not stay,
        "cost": winner,
        "spot": spot,
    }
