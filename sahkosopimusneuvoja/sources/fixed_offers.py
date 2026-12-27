"""Energiaviraston määräaikaisten sopimusten hintahistoria.

Lähde: Energiaviraston sähkön hintatilastot (energiavirasto.fi/sahkon-hintatilastot),
josta hinnat on kerätty kuukausittain tiedostoon. Rivit ovat muotoa

    kuukausi, sopimustyyppi, käyttäjäluokka, hinta c/kWh

Käyttäjäluokat ovat Energiaviraston kulutusluokkia: K1 2 000 kWh/v, K2 5 000,
L1 10 000, L2 15 000, M1 18 000, M2 25 000 kWh/v.
"""

from __future__ import annotations

import csv
from pathlib import Path

from ..config import SEED_DIR

HISTORY_FILE = "energiavirasto_hinnat.csv"

CLASS_CONSUMPTION_KWH = {
    "K1": 2000,
    "K2": 5000,
    "L1": 10000,
    "L2": 15000,
    "M1": 18000,
    "M2": 25000,
}


class HistoryError(ValueError):
    """Hintahistorian tiedostoa ei voitu lukea."""


def load_history(path: str | Path | None = None) -> dict[str, dict[tuple[str, str], float]]:
    """Lue hintahistoria: {YYYY-MM: {(sopimustyyppi, luokka): c/kWh}}.

    Tiedoston kuukausi kirjoitetaan muodossa 2026/03/01; avain lyhennetään muotoon 2026-03.
    """
    target = Path(path) if path else SEED_DIR / HISTORY_FILE
    if not target.exists():
        raise HistoryError(f"hintahistoriaa ei löydy: {target}")
    out: dict[str, dict[tuple[str, str], float]] = {}
    with target.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            month = row["month"].replace("/", "-")[:7]
            try:
                price = float(row["price_c_per_kwh"])
            except (KeyError, TypeError, ValueError):
                continue
            out.setdefault(month, {})[(row["contract_type"], row["type_user"])] = price
    if not out:
        raise HistoryError(f"{target}: ei hintarivejä")
    return out


def latest_month(history: dict[str, dict[tuple[str, str], float]]) -> str | None:
    """Uusin kuukausi, joka historiassa on."""
    return max(history) if history else None


def price(
    history: dict[str, dict[tuple[str, str], float]],
    month: str,
    contract_type: str,
    consumption_class: str,
) -> float | None:
    """Yhden rivin hinta tai None, jos sitä ei ole."""
    return history.get(month, {}).get((contract_type, consumption_class))
