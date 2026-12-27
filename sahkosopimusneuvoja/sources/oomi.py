"""Oomin sähkösopimusten hinnat (oomi.fi).

Sivu on tavallista HTML:ä, jossa jokainen tuotekortti on oma lohkonsa:
otsikko (`product-card__title`), kampanjatunniste, hintakenttä (`main-price__label`,
`main-price__value`, `main-price__unit`), mahdollinen kulutusvaikutusmerkintä ja
perusmaksu. Sama tuote voi näkyä sivulla useaan kertaan (välilehdet ja karusellit),
joten tuotteet poimitaan ensimmäisen esiintymän mukaan.

Tuotetyypit:
    spot      pörssisopimus, jossa on marginaali (c/kWh) + vaihtuva spot-hinta
    hybridi   kiinteä perushinta + kulutusvaikutus
    kiintea   kiinteä hinta koko kaudelle
    kausi     kiinteä hinta talvelle, marginaali + spot kesälle
    lisapalvelu  c/kWh-lisä (esim. alkuperätakuu), ei oma sopimus
    muu       puhelinliittymät, €/kk-palvelut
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

KIND_SPOT = "spot"
KIND_HYBRID = "hybridi"
KIND_FIXED = "kiintea"
KIND_SEASONAL = "kausi"
KIND_ADDON = "lisapalvelu"
KIND_OTHER = "muu"

COMPARABLE_KINDS = (KIND_SPOT, KIND_HYBRID, KIND_FIXED, KIND_SEASONAL)

SNAPSHOT_COLUMNS = [
    "product", "kind", "price", "unit", "label", "campaign",
    "base_fee", "free_months", "kv_reference", "summer_margin", "date",
]


@dataclass(frozen=True)
class Offer:
    """Yksi Oomin tuote sellaisena kuin sivu sen kertoo."""

    name: str
    kind: str
    price: float                       # c/kWh tai €/kk (unit kertoo kumpi)
    unit: str
    label: str = ""
    campaign: str = ""
    base_fee: float = 0.0              # perusmaksu €/kk kampanjan jälkeen
    free_months: int = 0               # montako ensimmäistä kuukautta perusmaksu on 0 €
    kv_reference: float | None = None   # Oomin ilmoittama keskimääräinen kulutusvaikutus
    summer_margin: float | None = None  # kausituote: kesäkauden (1.4-31.10) marginaali
    fetched: dt.date | None = None
    source: str = OOMI_URL


def _number(text: str) -> float | None:
    cleaned = text.replace("\xa0", "").replace(" ", "").replace(",", ".")
    match = re.search(r"-?\d+(?:\.\d+)?", cleaned)
    return float(match.group()) if match else None


def _text(raw: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", raw)).strip()


def _price_fields(text: str) -> list[tuple[str, float, str]]:
    """Poimi (etiketti, hinta, yksikkö) -kolmikot hintakentän tekstistä."""
    fields: list[list] = []
    label = ""
    token = re.compile(
        r'main-price__label">(.*?)</h4>|main-price__value">([^<]*)|main-price__unit">([^<]*)',
        re.S,
    )
    for label_text, value, unit in token.findall(text):
        if label_text:
            label = _text(label_text)
        elif value:
            number = _number(value)
            if number is not None:
                fields.append([label, number, ""])
        elif unit and fields:
            fields[-1][2] = unit.strip()
    return [(f[0], f[1], f[2]) for f in fields if f[2]]


def _base_fee(text: str) -> tuple[float, int]:
    """Perusmaksu: (€/kk kampanjan jälkeen, ilmaisten kuukausien määrä)."""
    free = re.search(
        r"Perusmaksu\s*0,00\s*€/kk\s*ensimmäiset\s*(\d+)\s*kk[^<]*?jälkeen\s*([\d,]+)\s*€/kk",
        text,
    )
    if free:
        return _number(free.group(2)) or 0.0, int(free.group(1))
    plain = re.search(r"Perusmaksu\s*([\d,]+)\s*€/kk", text)
    if plain:
        return _number(plain.group(1)) or 0.0, 0
    return 0.0, 0


def _kv_reference(text: str) -> float | None:
    match = re.search(r"Kulutusvaikutus\s*\(ka\s*([+-]?[\d,]+)\s*c/kwh\)", text, re.I)
    return _number(match.group(1)) if match else None


def _kind(fields: list[tuple[str, float, str]], kv_reference: float | None) -> str:
    if not fields:
        return KIND_OTHER
    if len(fields) > 1:
        return KIND_SEASONAL
    label, _price, unit = fields[0]
    if unit != "c/kWh":
        return KIND_OTHER
    if not label:
        return KIND_ADDON
    if kv_reference is not None:
        return KIND_HYBRID
    if label.lower().startswith("marginaali"):
        return KIND_SPOT
    if label.lower().startswith("energia"):
        return KIND_FIXED
    return KIND_OTHER


def _offer_from_block(block: str, fetched: dt.date | None) -> Offer | None:
    title = re.search(r'product-card__title">([^<]*)', block)
    if not title:
        return None
    name = _text(title.group(1))
    price_start = block.find("product-card__price")
    if price_start < 0:
        return None
    price_end = len(block)
    for marker in ("product-card__footer", "product-card__estimation", "product-card__banner"):
        position = block.find(marker, price_start)
        if 0 <= position < price_end:
            price_end = position
    segment = block[price_start:price_end]

    fields = _price_fields(segment)
    if not fields:
        return None
    kv_reference = _kv_reference(segment)
    kind = _kind(fields, kv_reference)
    label, price, unit = fields[0]

    campaign_match = re.search(r'product-card__campaign-tag"[^>]*>\s*([^<]+)', block)
    free_months = 0
    base_fee = 0.0
    if unit == "c/kWh":
        base_fee, free_months = _base_fee(_text(segment))

    summer_margin = None
    if kind == KIND_SEASONAL:
        for field_label, field_price, field_unit in fields[1:]:
            if field_label.lower().startswith("marginaali") and field_unit == "c/kWh":
                summer_margin = field_price

    return Offer(
        name=name,
        kind=kind,
        price=price,
        unit=unit,
        label=label,
        campaign=_text(campaign_match.group(1)) if campaign_match else "",
        base_fee=base_fee,
        free_months=free_months,
        kv_reference=kv_reference,
        summer_margin=summer_margin,
        fetched=fetched or dt.date.today(),
    )


def parse_products(html: str, fetched: dt.date | None = None) -> list[Offer]:
    """Poimi tuotekortit sivun HTML:stä (jokainen tuote kerran)."""
    offers: list[Offer] = []
    seen: set[str] = set()
    for block in re.split(r'(?=<section[^>]*class="product-card__header")', html)[1:]:
        offer = _offer_from_block(block, fetched)
        if offer is None or offer.name in seen:
            continue
        offers.append(offer)
        seen.add(offer.name)
    return offers


def comparable(offers: list[Offer]) -> list[Offer]:
    """Sopimukset, jotka voi hinnoitella kulutukselle."""
    return [offer for offer in offers if offer.kind in COMPARABLE_KINDS]


EXCLUDED_PRODUCTS = ("Oomi Vakaa",)


def drop_short_terms(offers: list[Offer]) -> list[Offer]:
    """Jätä pois 12 kk määräaikaiset ja Oomi Vakaa: vertailu tehdään 24 kk sopimuksilla."""
    return [
        offer
        for offer in offers
        if not offer.name.strip().endswith("12 kk")
        and offer.name.strip() not in EXCLUDED_PRODUCTS
    ]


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
        writer.writerow(SNAPSHOT_COLUMNS)
        for offer in offers:
            writer.writerow(
                [
                    offer.name,
                    offer.kind,
                    f"{offer.price:.2f}",
                    offer.unit,
                    offer.label,
                    offer.campaign,
                    f"{offer.base_fee:.2f}",
                    offer.free_months,
                    "" if offer.kv_reference is None else f"{offer.kv_reference:.2f}",
                    "" if offer.summer_margin is None else f"{offer.summer_margin:.2f}",
                    offer.fetched.isoformat() if offer.fetched else "",
                ]
            )
    return target


def _optional_float(row: dict[str, str], key: str) -> float | None:
    value = (row.get(key) or "").strip()
    return float(value) if value else None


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
            fetched = (row.get("date") or "").strip()
            offers.append(
                Offer(
                    name=row.get("product", ""),
                    kind=row.get("kind", KIND_OTHER),
                    price=price,
                    unit=row.get("unit", "c/kWh"),
                    label=row.get("label", ""),
                    campaign=row.get("campaign", ""),
                    base_fee=float(row.get("base_fee") or 0.0),
                    free_months=int(row.get("free_months") or 0),
                    kv_reference=_optional_float(row, "kv_reference"),
                    summer_margin=_optional_float(row, "summer_margin"),
                    fetched=dt.date.fromisoformat(fetched) if fetched else None,
                )
            )
    return offers
