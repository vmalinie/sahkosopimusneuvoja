import datetime as dt

from sahkosopimusneuvoja.sources import oomi

CARD = """
<section class="product-card__header">
  <h3 class="product-card__title">{name}</h3>
  {campaign}
</section>
<section class="product-card__description"><ul><li>Kuvaus</li></ul></section>
<section class="product-card__price">
  {price}
</section>
<section class="product-card__footer"><p>Alatunniste</p></section>
"""


def card(name, price, campaign=""):
    tag = f'<div class="product-card__campaign-tag" style="background-color: #fff38a">{campaign}</div>' if campaign else ""
    return CARD.format(name=name, price=price, campaign=tag)


HYBRID = """
<h4 class="main-price__label">Kiinteähintainen energia</h4>
<div><span class="main-price__value">9,19</span><span class="main-price__unit">c/kWh</span></div>
<div class="sub-price"><b>+/- Kulutusvaikutus (ka+0,05 c/kwh)</b></div>
<p class="sub-price">Perusmaksu 0,00 €/kk ensimmäiset 4 kk, jonka jälkeen 5,90 €/kk</p>
"""

SPOT = """
<h4 class="main-price__label">Marginaali</h4>
<div><span class="main-price__value">0,60</span><span class="main-price__unit">c/kWh</span></div>
<div class="main-price__info">+ Vaihtuva Spot-hinta</div>
<p class="sub-price">Perusmaksu 0,00 €/kk ensimmäiset 4 kk, jonka jälkeen 4,96 €/kk</p>
"""

FIXED = """
<h4 class="main-price__label">Energia</h4>
<div><span class="main-price__value">10,59</span><span class="main-price__unit">c/kWh</span></div>
<p class="sub-price">Perusmaksu 5,90 €/kk</p>
"""

SEASONAL = """
<h4 class="main-price__label"><span>Energia</span><span>(1.11-31.3)</span></h4>
<div><span class="main-price__value">12,49</span><span class="main-price__unit">c/kWh</span></div>
<h4 class="main-price__label"><span>Marginaali</span><span>(1.4-31.10)</span></h4>
<div><span class="main-price__value">0,50</span><span class="main-price__unit">c/kWh</span></div>
<p class="sub-price">Perusmaksu 5,90 €/kk</p>
"""

ADDON = """
<div><span class="main-price__value">1,72</span><span class="main-price__unit">c/kWh</span></div>
"""

MONTHLY = """
<div><span class="main-price__value">4,96</span><span class="main-price__unit">€/kk</span></div>
"""

PAGE = (
    card("Oomi Jousto 24 kk", HYBRID, campaign="4 kk ilmainen perusmaksu")
    + card("Oomi Jousto 24 kk", HYBRID, campaign="4 kk ilmainen perusmaksu")   # sama tuote kahdesti sivulla
    + card("Oomi Aktiivinen", SPOT)
    + card("Oomi Kiinteä 12 kk", FIXED)
    + card("Oomi Sesonki 12 kk", SEASONAL)
    + card("Oomi Uusiutuva", ADDON)
    + card("Oomi Hiilineutraali", MONTHLY)
)


def parse():
    return oomi.parse_products(PAGE, fetched=dt.date(2026, 12, 27))


def test_each_product_once_in_page_order():
    offers = parse()
    assert [o.name for o in offers] == [
        "Oomi Jousto 24 kk", "Oomi Aktiivinen", "Oomi Kiinteä 12 kk",
        "Oomi Sesonki 12 kk", "Oomi Uusiutuva", "Oomi Hiilineutraali",
    ]


def test_hybrid_has_kulutusvaikutus_and_campaign_base_fee():
    offer = parse()[0]
    assert (offer.kind, offer.price, offer.label) == (oomi.KIND_HYBRID, 9.19, "Kiinteähintainen energia")
    assert offer.kv_reference == 0.05
    assert (offer.base_fee, offer.free_months) == (5.90, 4)
    assert offer.campaign == "4 kk ilmainen perusmaksu"


def test_spot_fixed_seasonal_addon_and_monthly_products():
    spot, fixed, seasonal, addon, monthly = parse()[1:]
    assert (spot.kind, spot.price) == (oomi.KIND_SPOT, 0.60)
    assert (spot.base_fee, spot.free_months) == (4.96, 4)
    assert (fixed.kind, fixed.price) == (oomi.KIND_FIXED, 10.59)
    assert (fixed.base_fee, fixed.free_months) == (5.90, 0)
    assert (seasonal.kind, seasonal.price, seasonal.summer_margin) == (oomi.KIND_SEASONAL, 12.49, 0.50)
    assert seasonal.label == "Energia (1.11-31.3)"
    assert (addon.kind, addon.price, addon.unit) == (oomi.KIND_ADDON, 1.72, "c/kWh")
    assert (monthly.kind, monthly.unit) == (oomi.KIND_OTHER, "€/kk")


def test_comparable_excludes_addons_and_other_products():
    assert {o.kind for o in oomi.comparable(parse())} == {
        oomi.KIND_HYBRID, oomi.KIND_SPOT, oomi.KIND_FIXED, oomi.KIND_SEASONAL,
    }
    assert len(oomi.comparable(parse())) == 4


def test_snapshot_round_trip(tmp_path):
    offers = parse()
    path = oomi.save_snapshot(offers, tmp_path / "oomi.csv")
    loaded = oomi.load_snapshot(path)
    assert loaded == offers


def test_shipped_snapshot_is_usable():
    offers = oomi.load_snapshot()
    assert offers, "oletustiedosto sahkosopimusneuvoja/data/seed/oomi_offers.csv puuttuu"
    assert all(o.fetched for o in offers)
    assert any(o.kind == oomi.KIND_HYBRID for o in offers)
    assert all(o.base_fee >= 0 and o.free_months >= 0 for o in offers)


def test_drop_short_terms_removes_12_month_contracts():
    offers = [
        oomi.Offer("Oomi Jousto 24 kk", oomi.KIND_HYBRID, 9.19, "c/kWh"),
        oomi.Offer("Oomi Jousto 12 kk", oomi.KIND_HYBRID, 9.79, "c/kWh"),
        oomi.Offer("Oomi Kiinteä 12 kk", oomi.KIND_FIXED, 10.59, "c/kWh"),
        oomi.Offer("Oomi Kiinteä 24 kk", oomi.KIND_FIXED, 9.99, "c/kWh"),
        oomi.Offer("Oomi Aktiivinen", oomi.KIND_SPOT, 0.60, "c/kWh"),
        oomi.Offer("Oomi Sesonki 12 kk", oomi.KIND_SEASONAL, 12.49, "c/kWh"),
        oomi.Offer("Oomi Vakaa", oomi.KIND_FIXED, 13.90, "c/kWh"),
    ]
    assert [o.name for o in oomi.drop_short_terms(offers)] == [
        "Oomi Jousto 24 kk", "Oomi Kiinteä 24 kk", "Oomi Aktiivinen",
    ]


def test_shipped_snapshot_has_no_12_month_contracts_after_filtering():
    offers = oomi.drop_short_terms(oomi.comparable(oomi.load_snapshot()))
    assert offers
    assert not any(o.name.endswith("12 kk") for o in offers)
    assert not any(o.name == "Oomi Vakaa" for o in offers)
