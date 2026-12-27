import datetime as dt

import pytest

from sahkosopimusneuvoja.sources import futures

SETTLEMENT_HTML = """
<table><thead><tr><th>Date</th><th>Open</th><th>High</th><th>Low</th><th>Settl.</th></tr></thead>
<tbody>
<tr><td>24/12/2026</td><td>-</td><td>-</td><td>-</td><td>127.41</td></tr>
<tr><td>23/12/2026</td><td>129.00</td><td>130.50</td><td>127.40</td><td>127.41</td></tr>
<tr><td>22/12/2026</td><td>126.15</td><td>127.50</td><td>124.85</td><td>-</td></tr>
</tbody></table>
"""


def test_blocks_follow_the_forward_market_structure():
    blocks = futures.blocks(dt.date(2026, 12, 27))
    summary = [(b.kind, b.expiry.isoformat(), b.months[0]) for b in blocks]
    assert summary == [
        ("month", "2026-12-31", (2026, 12)),
        ("month", "2027-01-31", (2027, 1)),
        ("month", "2027-02-28", (2027, 2)),
        ("month", "2027-03-31", (2027, 3)),
        ("quarter", "2027-06-30", (2027, 4)),
        ("quarter", "2027-09-30", (2027, 7)),
        ("quarter", "2027-12-31", (2027, 10)),
        ("year", "2028-12-31", (2028, 1)),
    ]


def test_blocks_cover_every_horizon_month_once():
    for today in (dt.date(2026, 12, 27), dt.date(2026, 6, 10), dt.date(2025, 10, 1)):
        covered = [m for b in futures.blocks(today) for m in b.months]
        assert len(covered) == len(set(covered))
        # ensimmäisestä kuukaudesta eteenpäin katkeamatta
        start = futures.month_index(today.year, today.month)
        expected = [futures.from_month_index(i) for i in range(start, start + len(covered))]
        assert covered == expected
        assert len(covered) >= futures.HORIZON_MONTHS


def test_product_codes_pair_system_price_with_finnish_epad():
    block = futures.blocks(dt.date(2026, 12, 27))[0]
    assert (block.system_product, block.epad_product) == ("NSBM", "HLBM")
    quarter = futures.blocks(dt.date(2026, 12, 27))[4]
    assert (quarter.system_product, quarter.epad_product) == ("NSBQ", "HLBQ")


def test_parse_settlements_reads_date_and_settlement():
    parsed = futures.parse_settlements(SETTLEMENT_HTML)
    assert parsed == [
        (dt.date(2026, 12, 24), 127.41),
        (dt.date(2026, 12, 23), 127.41),
    ]


def test_parse_settlements_accepts_negative_epad():
    html = "<tr><td>23/12/2026</td><td>-18.00</td><td>-18.00</td><td>-19.00</td><td>-19.00</td></tr>"
    assert futures.parse_settlements(html) == [(dt.date(2026, 12, 23), -19.00)]


def test_fetch_curve_adds_epad_and_converts_units(monkeypatch):
    def fake_series(product, expiry, sessions=2):
        if product.startswith("NSB"):
            return {dt.date(2026, 12, 23): 100.0}
        return {dt.date(2026, 12, 23): -20.0}

    monkeypatch.setattr(futures, "fetch_series", fake_series)
    curve = futures.fetch_curve(dt.date(2026, 12, 27))
    assert curve.as_of == dt.date(2026, 12, 23)
    price, kind = curve.prices["2027-01"]
    assert kind == "month"
    # (100 - 20) EUR/MWh = 8 c/kWh verottomana, 25,5 % ALV -> 10,04 c/kWh
    assert price == pytest.approx(8.0 * 1.255)


def test_fetch_curve_uses_the_day_cache(monkeypatch):
    calls = []

    def fake_series(product, expiry, sessions=2):
        calls.append(product)
        return {dt.date(2026, 12, 23): 1.0}

    monkeypatch.setattr(futures, "fetch_series", fake_series)
    first = futures.fetch_curve(dt.date(2026, 12, 27))
    count = len(calls)
    second = futures.fetch_curve(dt.date(2026, 12, 27))
    assert len(calls) == count              # toinen kutsu tulee välimuistista
    assert second.prices == first.prices
    assert first.as_of == second.as_of


def test_year_block_is_spread_with_previous_year_shape():
    raw = {f"2027-{m:02d}": (float(10 * m), "quarter") for m in range(1, 13)}
    raw["2027-01"] = (100.0, "quarter")            # kallis tammikuu, halpa kesä
    raw["2027-07"] = (20.0, "quarter")
    raw.update({f"2028-{m:02d}": (60.0, "year") for m in range(1, 13)})
    spread = futures.spread_year_blocks(raw)

    vuosi = [spread[f"2028-{m:02d}"][0] for m in range(1, 13)]
    assert sum(vuosi) / 12 == pytest.approx(60.0)                  # vuosikeskiarvo säilyy
    assert vuosi[0] > vuosi[6]                                     # tammikuu kalliimpi
    assert vuosi[0] / vuosi[6] == pytest.approx(100.0 / 20.0)      # sama kausimuoto
    assert [spread[f"2028-{m:02d}"][1] for m in range(1, 13)] == ["year"] * 12


def test_year_block_stays_flat_without_previous_year():
    raw = {f"2028-{m:02d}": (60.0, "year") for m in range(1, 13)}
    spread = futures.spread_year_blocks(raw)
    assert all(spread[key][0] == 60.0 for key in raw)
