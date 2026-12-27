"""Asetukset, polut ja yksiköt — yhdessä paikassa."""

from __future__ import annotations

import datetime as dt
import os
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
SEED_DIR = PACKAGE_DIR / "data" / "seed"

# Aikavyöhyke: suomen aika UTC+2 sellaisenaan (kesäaikaa ei huomioida, kuten ei
# kulutusdatassakaan — Datahubin lukemat ovat UTC:tä ja kellonajat tulkitaan +2:lla).
TZ_LOCAL = dt.timezone(dt.timedelta(hours=2), "UTC+2")

# Sähkön arvonlisävero Suomessa: 24 % 31.8.2024 asti, 25,5 % 1.9.2024 alkaen.
VAT_CHANGE = dt.date(2024, 9, 1)
VAT_24 = 0.24
VAT_255 = 0.255


def cache_dir() -> Path:
    """Käyttäjäkohtainen välimuisti (ympäristömuuttuja tai ~/.cache)."""
    raw = os.environ.get("SAHKOSOPIMUSNEUVOJA_CACHE")
    path = Path(raw).expanduser() if raw else Path.home() / ".cache" / "sahkosopimusneuvoja"
    path.mkdir(parents=True, exist_ok=True)
    return path


def vat_factor(day: dt.date) -> float:
    """Arvonlisäverokerroin (1.24 tai 1.255) päivälle."""
    return 1.0 + (VAT_255 if day >= VAT_CHANGE else VAT_24)


def eur_mwh_to_c_kwh(price_eur_mwh: float, day: dt.date) -> float:
    """EUR/MWh (veroton) -> c/kWh (verollinen) päivän arvonlisäverolla.

    1 EUR/MWh = 0,1 c/kWh.
    """
    return price_eur_mwh / 10.0 * vat_factor(day)


def month_index(year: int, month: int) -> int:
    """Kuukausi kokonaisluvuksi; peräkkäiset kuukaudet ovat peräkkäisiä lukuja."""
    return year * 12 + (month - 1)


def from_month_index(index: int) -> tuple[int, int]:
    """Käänteinen: (vuosi, kuukausi)."""
    return index // 12, index % 12 + 1
