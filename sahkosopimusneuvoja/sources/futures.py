"""Sähkön futuurihinnat: Suomen alueen forward-käyrä Euronextista.

Suomen aluehinta saadaan kahden tuotteen summana:
    järjestelmähinta (NSBM / NSBQ / NSBY) + Suomen alue-ero EPAD (HLBM / HLBQ / HLBY).
Molemmat noteerataan Euronextissa EUR/MWh verottomina; tässä summa muunnetaan
verollisiksi c/kWh:ksi ja jokainen kuukausi saa oman hinnan siltä jaksolta (kuukausi-,
vuosineljännes- tai vuosisopimus), jonka sisään se kuuluu.

Käyrän rakenne noudattaa Pohjoismaisen markkinan likviditeettiä: kuukausisopimuksia
lähimmille kuukausille, vuosineljännessopimuksia pidemmälle ja vuosisopimuksia kauimmaksi.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from dataclasses import dataclass
from pathlib import Path

from ..config import cache_dir, eur_mwh_to_c_kwh, from_month_index, month_index
from ..net import http_get

EURONEXT_URL = (
    "https://live.euronext.com/en/ajax/settlements/getHistoricalPrice/"
    "{product}-DAMS?fOrO=F&md={expiry}&modeBascule=true&classSubType=PWFUT&nbSession={sessions}"
)

KIND_MONTH = "month"
KIND_QUARTER = "quarter"
KIND_YEAR = "year"

PRODUCTS = {
    KIND_MONTH: ("NSBM", "HLBM"),
    KIND_QUARTER: ("NSBQ", "HLBQ"),
    KIND_YEAR: ("NSBY", "HLBY"),
}

MONTHLY_MIN = 3                 # vähintään näin monta kuukausisopimusta
HORIZON_MONTHS = 24             # käyrä kahdeksi vuodeksi eteenpäin


class FuturesError(RuntimeError):
    """Futuureja ei saatu haettua."""


@dataclass(frozen=True)
class Block:
    """Yksi forward-sopimus: jakso, jonka hinta on sama kaikilla sen kuukausilla."""

    kind: str                                   # "month" | "quarter" | "year"
    expiry: dt.date                             # sopimuksen viimeinen päivä
    months: tuple[tuple[int, int], ...]         # (vuosi, kuukausi) -parit

    @property
    def system_product(self) -> str:
        return PRODUCTS[self.kind][0]

    @property
    def epad_product(self) -> str:
        return PRODUCTS[self.kind][1]


@dataclass(frozen=True)
class ForwardCurve:
    """Valmis forward-käyrä: {YYYY-MM: (c/kWh verollinen, sopimustyyppi)}."""

    as_of: dt.date
    prices: dict[str, tuple[float, str]]


def _last_day(year: int, month: int) -> dt.date:
    first_next = dt.date(year + (month == 12), month % 12 + 1, 1)
    return first_next - dt.timedelta(days=1)


def _months_between(start: int, count: int) -> tuple[tuple[int, int], ...]:
    return tuple(from_month_index(index) for index in range(start, start + count))


def blocks(today: dt.date, horizon_months: int = HORIZON_MONTHS) -> list[Block]:
    """Käyrän rakenne: kuukaudet -> vuosineljännekset -> vuodet.

    Kuukausisopimuksia otetaan vähintään MONTHLY_MIN ja siitä eteenpäin vuosineljänneksen
    alkuun; sen jälkeen neljännessopimuksia seuraavan kalenterivuoden loppuun ja lopuksi
    vuosisopimuksia, kunnes horisontti on katettu. Viimeinen sopimus voi ulottua hieman
    horisontin yli, jotta jokaisella horisontin kuukaudella on hinta.
    """
    start = month_index(today.year, today.month)
    horizon_end = start + horizon_months
    index = start
    out: list[Block] = []

    while True:
        year, month = from_month_index(index)
        out.append(Block(KIND_MONTH, _last_day(year, month), ((year, month),)))
        index += 1
        if index >= horizon_end:
            return out
        if index - start >= MONTHLY_MIN and from_month_index(index)[1] in (1, 4, 7, 10):
            break

    quarter_end = month_index(today.year + 2, 1)
    while index < min(quarter_end, horizon_end):
        months = _months_between(index, 3)
        out.append(Block(KIND_QUARTER, _last_day(*months[-1]), months))
        index += 3

    while index < horizon_end and from_month_index(index)[1] == 1:
        months = _months_between(index, 12)
        out.append(Block(KIND_YEAR, _last_day(*months[-1]), months))
        index += 12

    return out


def _to_float(text: str) -> float | None:
    cleaned = text.replace("\xa0", "").replace(" ", "").replace(",", ".")
    match = re.search(r"-?\d+(?:\.\d+)?", cleaned)
    return float(match.group()) if match else None


def parse_settlements(html: str) -> list[tuple[dt.date, float]]:
    """Poimi Euronextin selvityshtml:stä (päivä, EUR/MWh) -parit."""
    out: list[tuple[dt.date, float]] = []
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S):
        cells = [
            re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", cell)).strip()
            for cell in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, re.S)
        ]
        if len(cells) != 5 or not cells[0][:1].isdigit():
            continue
        try:
            day = dt.datetime.strptime(cells[0], "%d/%m/%Y").date()
        except ValueError:
            continue
        value = _to_float(cells[4])
        if value is not None:
            out.append((day, value))
    return out


def fetch_series(product: str, expiry: dt.date, sessions: int = 2) -> dict[dt.date, float]:
    """Hae yhden sopimuksen selvityshinnat: {päivä: EUR/MWh}."""
    url = EURONEXT_URL.format(
        product=product,
        expiry=expiry.strftime("%d-%m-%Y"),
        sessions=sessions,
    )
    try:
        html = http_get(url, timeout=40)
    except RuntimeError as exc:
        raise FuturesError(f"{product} {expiry}: {exc}") from exc
    series = dict(parse_settlements(html))
    if not series:
        raise FuturesError(f"{product} {expiry}: ei hintoja")
    return series


def spread_year_blocks(raw: dict[str, tuple[float, str]]) -> dict[str, tuple[float, str]]:
    """Jaa vuosisopimuksen hinta kuukausille edellisen 12 kuukauden kausimuodolla.

    Vuosisopimus on vuosikeskiarvo: sellaisenaan se hävittäisi juuri sen kauden, joka
    ratkaisee talvipainotteisen laskun. Muoto otetaan saman käyrän edelliseltä
    vuodelta ja skaalataan niin, että kuukausien keskiarvo on kaupiteltu vuosihinta.
    """
    out = dict(raw)
    years = sorted({int(key[:4]) for key, (_price, kind) in raw.items() if kind == KIND_YEAR})
    for year in years:
        keys = [f"{year}-{month:02d}" for month in range(1, 13)]
        previous = [f"{year - 1}-{month:02d}" for month in range(1, 13)]
        if not all(key in raw and raw[key][1] == KIND_YEAR for key in keys):
            continue
        if not all(key in raw and raw[key][1] != KIND_YEAR for key in previous):
            continue
        shape = [raw[key][0] for key in previous]
        total = sum(shape)
        if total <= 0:
            continue
        year_price = raw[keys[0]][0]
        for key, value in zip(keys, shape):
            out[key] = (year_price * value / total * 12, KIND_YEAR)
    return out


def _cache_path(day: dt.date) -> Path:
    return cache_dir() / f"forward_curve_{day.isoformat()}.json"


def fetch_curve(today: dt.date | None = None, use_cache: bool = True) -> ForwardCurve:
    """Hae Suomen alueen forward-käyrä (järjestelmähinta + EPAD) ja välimuistita se päiväksi.

    Välimuistiin tallennetaan veroton EUR/MWh ja selvityspäivä; c/kWh lasketaan luettaessa
    selvityspäivän arvonlisäverolla.
    """
    today = today or dt.date.today()
    path = _cache_path(today)
    raw: dict[str, tuple[float, str]] = {}
    as_of: dt.date | None = None

    if use_cache and path.exists():
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
            as_of = dt.date.fromisoformat(document["as_of"])
            raw = {m: (float(v[0]), str(v[1])) for m, v in document["eur_mwh"].items()}
        except (KeyError, ValueError, json.JSONDecodeError, IndexError):
            raw, as_of = {}, None

    if not raw:
        settlement_dates: list[dt.date] = []
        for block in blocks(today):
            try:
                system = fetch_series(block.system_product, block.expiry)
                epad = fetch_series(block.epad_product, block.expiry)
            except (FuturesError, RuntimeError):
                continue
            common = sorted(set(system) & set(epad))
            if not common:
                continue
            day = common[-1]
            area_price = system[day] + epad[day]
            for year, month in block.months:
                raw[f"{year:04d}-{month:02d}"] = (area_price, block.kind)
            settlement_dates.append(day)
        if not raw:
            raise FuturesError("forward-käyrästä ei saatu yhtään hintaakaan")
        as_of = max(settlement_dates)
        try:
            path.write_text(
                json.dumps(
                    {
                        "as_of": as_of.isoformat(),
                        "eur_mwh": {m: [v[0], v[1]] for m, v in sorted(raw.items())},
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
        except OSError:
            pass

    assert as_of is not None
    spread = spread_year_blocks(raw)
    prices = {m: (eur_mwh_to_c_kwh(v, as_of), kind) for m, (v, kind) in spread.items()}
    return ForwardCurve(as_of=as_of, prices=prices)


def latest_cache() -> Path | None:
    """Uusin välimuistiin tallennettu käyrä."""
    files = sorted(cache_dir().glob("forward_curve_*.json"))
    return files[-1] if files else None


def ensure_curve(today: dt.date | None = None) -> tuple[ForwardCurve, str | None]:
    """Palauta käyrä: tämän päivän välimuistista tai verkosta, hätätilassa uusimmasta.

    Jos tälle päivälle ei ole vielä välimuistia, käyrä haetaan verkosta ja tallennetaan.
    Jos haku epäonnistuu, palataan uusimpaan tallennettuun käyrään; huomautus kertoo
    silloin sekä haun että selvityspäivän. Palauttaa (käyrä, huomautus).
    """
    today = today or dt.date.today()
    if _cache_path(today).exists():
        return fetch_curve(today), None
    try:
        return fetch_curve(today), None
    except (FuturesError, RuntimeError) as exc:
        latest = latest_cache()
        if latest is None:
            raise
        day = dt.date.fromisoformat(latest.stem.rsplit("_", 1)[-1])
        curve = fetch_curve(day)
        note = (f"futuurikäyrä on välimuistista (haettu {day.isoformat()}), "
                f"selvityspäivä {curve.as_of.isoformat()}: {exc}")
        return curve, note
