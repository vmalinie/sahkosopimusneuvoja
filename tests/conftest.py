import pytest


@pytest.fixture(autouse=True)
def oma_valimuisti(tmp_path, monkeypatch):
    """Jokainen testi saa oman välimuistihakemiston."""
    monkeypatch.setenv("SAHKOSOPIMUSNEUVOJA_CACHE", str(tmp_path / "cache"))


def _rivit(kk: int, vuosi: int = 2025) -> list[str]:
    """Täysi kuukausi tuntilukemia, 1,0 kWh joka tunti (paikallista aikaa)."""
    import datetime as dt

    alku = dt.datetime(vuosi, kk, 1, tzinfo=dt.timezone.utc) - dt.timedelta(hours=2)
    rivit = []
    for tunti in range(28 * 24 if kk == 2 else 31 * 24 if kk in (1, 3, 5, 7, 8, 10, 12) else 30 * 24):
        aika = alku + dt.timedelta(hours=tunti)
        rivit.append(
            f"1000000000000000000000000000001;Kulutus;PT1H;KWH;OK;"
            f"{aika.strftime('%Y-%m-%dT%H:%M:%SZ')};1,0;OK"
        )
    return rivit


@pytest.fixture
def kahden_kuukauden_csv():
    """Tammi- ja helmikuu 2025, 1,0 kWh tunneilta, Datahubin otsikolla."""
    otsikko = "Mittauspisteen tunnus;Tuotteen tyyppi;Resoluutio;Yksikkötyyppi;Lukeman tyyppi;Alkuaika;Määrä;Laatu"
    return "\ufeff" + otsikko + "\n" + "\n".join(_rivit(1) + _rivit(2)) + "\n"


@pytest.fixture
def tasahinnat():
    """Jokaiselle tammi-helmikuun 2025 paikalliselle tunnille hinta 10,0 c/kWh."""
    import datetime as dt

    hinnat = {}
    paiva = dt.date(2025, 1, 1)
    while paiva <= dt.date(2025, 2, 28):
        for tunti in range(24):
            hinnat[(paiva.isoformat(), tunti, 0)] = 10.0
        paiva += dt.timedelta(days=1)
    return hinnat


@pytest.fixture
def keinokayra():
    """24 kuukautta 2025-03 alkaen: talvikuukaudet 12 c/kWh, muut 5 c/kWh."""
    import datetime as dt

    from sahkosopimusneuvoja.config import from_month_index, month_index
    from sahkosopimusneuvoja.sources.futures import ForwardCurve

    prices = {}
    alku = month_index(2025, 3)
    for offset in range(24):
        vuosi, kuukausi = from_month_index(alku + offset)
        prices[f"{vuosi}-{kuukausi:02d}"] = (
            12.0 if kuukausi in (1, 2, 3, 11, 12) else 5.0,
            "month",
        )
    return ForwardCurve(as_of=dt.date(2025, 3, 1), prices=prices)
