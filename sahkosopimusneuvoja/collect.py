"""Kerää tietolähteet välimuistiin komentoriviltä.

    python3 -m sahkosopimusneuvoja.collect spot --alku 2023-01-01
    python3 -m sahkosopimusneuvoja.collect futuurit
    python3 -m sahkosopimusneuvoja.collect oomi
    python3 -m sahkosopimusneuvoja.collect kiinteat

Kaikki kirjoittaa välimuistiin (~/.cache/sahkosopimusneuvoja tai
SAHKOSOPIMUSNEUVOJA_CACHE). Kiinteiden sopimusten hinnat luetaan mukana
toimitettavasta Energiaviraston historiasta (energiavirasto.fi vastasi 403).
"""

from __future__ import annotations

import argparse
import datetime as dt

from .config import cache_dir
from .sources import fixed_offers, futures, oomi, spot


def _spot(args: argparse.Namespace) -> int:
    start = dt.date.fromisoformat(args.alku)
    end = dt.date.fromisoformat(args.loppu) if args.loppu else dt.date.today()
    prices, warning = spot.refresh(start, end)
    print(f"spot: {len(prices)} hintaa ajalle {min(k[0] for k in prices)} - {max(k[0] for k in prices)}")
    if warning:
        print(f"varoitus: {warning}")
    return 0


def _futures(_args: argparse.Namespace) -> int:
    curve = futures.fetch_curve()
    kinds = {kind: 0 for kind in (futures.KIND_MONTH, futures.KIND_QUARTER, futures.KIND_YEAR)}
    for _price, kind in curve.prices.values():
        kinds[kind] += 1
    first, last = min(curve.prices), max(curve.prices)
    print(f"futuurit: selvityspäivä {curve.as_of}, {len(curve.prices)} kuukautta {first} - {last}")
    print("  " + ", ".join(f"{kind} {count}" for kind, count in kinds.items()))
    return 0


def _oomi(_args: argparse.Namespace) -> int:
    try:
        offers = oomi.fetch_offers()
    except RuntimeError as exc:
        offers = oomi.load_snapshot()
        print(f"varoitus: {exc}; käytetään tallennettua tilannetta ({len(offers)} tuotetta)")
        return 1 if not offers else 0
    path = oomi.save_snapshot(offers)
    prices = [o for o in offers if o.unit == "c/kWh"]
    print(f"oomi: {len(offers)} tuotetta, {len(prices)} c/kWh-hintaa -> {path}")
    for offer in prices:
        print(f"  {offer.name}: {offer.price:.2f} c/kWh ({offer.label})".rstrip())
    return 0


def _fixed(_args: argparse.Namespace) -> int:
    history = fixed_offers.load_history()
    month = fixed_offers.latest_month(history)
    print(f"kiinteät: {len(history)} kuukautta, uusin {month}")
    for (contract, user_class), price in sorted(history[month].items()):
        print(f"  {contract}, {user_class}: {price:.2f} c/kWh")
    print("(historia luetaan toimitetusta tiedostosta; Energiavirasto vastasi 403)")
    return 0


COMMANDS = {"spot": _spot, "futuurit": _futures, "oomi": _oomi, "kiinteat": _fixed}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sahkosopimusneuvoja.collect", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    spot_parser = commands.add_parser("spot", help="Eleringin day-ahead-hinnat")
    spot_parser.add_argument("--alku", required=True, help="ensimmäinen päivä, esim. 2023-01-01")
    spot_parser.add_argument("--loppu", help="päivä alun jälkeen (oletus: tänään)")
    for name in ("futuurit", "oomi", "kiinteat"):
        commands.add_parser(name)
    args = parser.parse_args(argv)
    print(f"välimuisti: {cache_dir()}")
    return COMMANDS[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())
