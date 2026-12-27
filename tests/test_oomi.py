import datetime as dt

from sahkosopimusneuvoja.sources import oomi

PAGE = """
<div class="product-card">
  <h3 class="product-card__title">Oomi Kiinteä 12 kk</h3>
  <section class="product-card__price">
    <h4 class="main-price__label">Energia</h4>
    <span class="main-price__value">10,59</span>
    <span class="main-price__unit">c/kWh</span>
  </section>
  <span class="campaign-tag">2 kk ilmainen perusmaksu</span>
</div>
<div class="product-card">
  <h3 class="product-card__title">Oomi Aktiivinen</h3>
  <section class="product-card__price">
    <h4 class="main-price__label">Marginaali</h4>
    <span class="main-price__value">0,60</span>
    <span class="main-price__unit">c/kWh</span>
  </section>
</div>
"""


def test_parse_products_reads_name_price_label_and_campaign():
    offers = oomi.parse_products(PAGE, fetched=dt.date(2026, 12, 27))
    assert [o.name for o in offers] == ["Oomi Kiinteä 12 kk", "Oomi Aktiivinen"]
    first, second = offers
    assert (first.price, first.unit, first.label) == (10.59, "c/kWh", "Energia")
    assert first.campaign == "2 kk ilmainen perusmaksu"
    assert first.fetched == dt.date(2026, 12, 27)
    assert second.campaign == ""
    assert second.label == "Marginaali"


def test_snapshot_round_trip(tmp_path):
    offers = oomi.parse_products(PAGE, fetched=dt.date(2026, 12, 27))
    path = oomi.save_snapshot(offers, tmp_path / "oomi.csv")
    loaded = oomi.load_snapshot(path)
    assert [(o.name, o.price, o.unit, o.label, o.campaign, o.fetched) for o in loaded] == [
        (o.name, o.price, o.unit, o.label, o.campaign, o.fetched) for o in offers
    ]


def test_shipped_snapshot_is_usable():
    offers = oomi.load_snapshot()
    assert offers, "oletustiedosto sahkosopimusneuvoja/data/seed/oomi_offers.csv puuttuu"
    assert any("c/kWh" == o.unit for o in offers)
    assert all(o.fetched for o in offers)
