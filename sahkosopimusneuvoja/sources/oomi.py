"""Oomin sähkösopimusten hinnat (oomi.fi).

Sivu on tavallista HTML:ä, jossa jokainen tuotekortti alkaa otsikolla
`product-card__title` ja sisältää hintakentän (`main-price__label`,
`main-price__value`, `main-price__unit`) sekä mahdollisen kampanjatunnisteen.
Hinnat ovat kuluttajahintoja (c/kWh tai €/kk) sellaisinaan, kuten sivu ne näyttää.
"""

from __future__ import annotations

import csv
import datetime as dt
import re
from dataclasses import dataclass
from pathlib import Path

from ..config import SEED_DIR, cache_dir
from ..net import http_get

OOMI_URL = "https://oomi.fi/sahko/sahkosopimukset/"
SNAPSHOT_FILE = "oomi_offers.csv"


@dataclass(frozen=True)
class Offer:
    """Yksi Oomin tuote: hinta ja yksikkö sellaisenaan kuin sivu ne kertoo."""

    name: str
    price: float
    unit: str                    # "c/kWh" tai "€/kk"
    label: str = ""              # esim. "Kiinteähintainen energia", "Marginaali"
    campaign: str = ""           # esim. "4 kk ilmainen perusmaksu"
    fetched: dt.date | None = None
    source: str = OOMI_URL


def _number(text: str) -> float | None:
    cleaned = text.replace("\xa0", "").replace(" ", "").replace(",", ".")
    match = re.search(r"-?\d+(?:\.\d+)?", cleaned)
    return float(match.group()) if match else None


def parse_products(html: str, fetched: dt.date | None = None) -> list[Offer]:
    """Poimi tuotekortit sivun HTML:stä."""
    offers: list[Offer] = []
    seen: set[str] = set()
    for chunk in re.split(r'product-card__title">', html)[1:]:
        name = chunk.split("<", 1)[0].strip()
        if not name or name in seen:
            continue
        block = chunk[:4000]
        value_match = re.search(r'main-price__value">\s*([^<]*)', block)
        unit_match = re.search(r'main-price__unit">\s*([^<]*)', block)
        if not (value_match and unit_match):
            continue
        price = _number(value_match.group(1))
        if price is None:
            continue
        label = re.search(r'main-price__label">\s*([^<]*)', block)
        campaign = re.search(r'campaign-tag"[^>]*>\s*([^<]+)', block)
        offers.append(
            Offer(
                name=name,
                price=price,
                unit=unit_match.group(1).strip(),
                label=label.group(1).strip() if label else "",
                campaign=campaign.group(1).strip() if campaign else "",
                fetched=fetched or dt.date.today(),
            )
        )
        seen.add(name)
    return offers


def fetch_offers(url: str = OOMI_URL) -> list[Offer]:
    """Hae Oomin tuotteet ja hinnat juuri nyt."""
    try:
        html = http_get(url)
    except RuntimeError as exc:
        raise RuntimeError(f"oomi.fi: {exc}") from exc
    offers = parse_products(html, fetched=dt.date.today())
    if not offers:
        raise RuntimeError("oomi.fi: tuotteita ei löytynyt sivulta")
    return offers


def save_snapshot(offers: list[Offer], path: str | Path | None = None) -> Path:
    """Tallenna tarjoukset CSV:hen (oletus: välimuisti)."""
    target = Path(path) if path else cache_dir() / SNAPSHOT_FILE
    with target.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["product", "price", "unit", "label", "campaign", "date"])
        for offer in offers:
            writer.writerow(
                [
                    offer.name,
                    f"{offer.price:.2f}",
                    offer.unit,
                    offer.label,
                    offer.campaign,
                    offer.fetched.isoformat() if offer.fetched else "",
                ]
            )
    return target


def load_snapshot(path: str | Path | None = None) -> list[Offer]:
    """Lue tallennettu tarjouslista (välimuisti tai toimitettu oletustiedosto)."""
    target = Path(path) if path else cache_dir() / SNAPSHOT_FILE
    if not target.exists():
        target = SEED_DIR / SNAPSHOT_FILE
    if not target.exists():
        return []
    offers: list[Offer] = []
    with target.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            try:
                price = float(row["price"])
            except (KeyError, TypeError, ValueError):
                continue
            fetched = row.get("date") or ""
            offers.append(
                Offer(
                    name=row.get("product", ""),
                    price=price,
                    unit=row.get("unit", "c/kWh"),
                    label=row.get("label", ""),
                    campaign=row.get("campaign", ""),
                    fetched=dt.date.fromisoformat(fetched) if fetched else None,
                )
            )
    return offers
