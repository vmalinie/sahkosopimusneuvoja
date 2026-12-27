# Sähkösopimusneuvoja

Kertoo, mitä sähkösopimus tulisi maksamaan **sinun** kulutuksellasi: pörssisopimus,
hybridi ja kiinteähintainen rinnakkain, oman mitatun kulutuksen pohjalta.

Paikallinen web-käyttöliittymä, vain Pythonin standardikirjasto. Kulutustiedosto
(Fingrid Datahubin CSV-vienti) lähetetään vain omalle koneelle (127.0.0.1) eikä sitä
tallenneta.

## Ajo

```bash
python3 -m sahkosopimusneuvoja.gui            # avaa http://127.0.0.1:8765
python3 -m sahkosopimusneuvoja.gui --port 9000 --no-browser

python3 -m sahkosopimusneuvoja.collect spot --alku 2023-01-01
python3 -m sahkosopimusneuvoja.collect futuurit
python3 -m sahkosopimusneuvoja.collect oomi
python3 -m sahkosopimusneuvoja.collect kiinteat
```

## Tila

**Vaihe 1 — käyttöliittymä (valmis).**
- Kulutustiedosto (Datahubin CSV) ja tiedostonimi + rivimäärä
- Ajanjakso: oletus tammikuu 2024 – viimeisin täysi kuukausi; käyttäjä voi valita
  alun ja lopun kuukausivalitsimilla
- Viimeisin täysi kuukausi luetaan tiedostosta (UTC-aikaleimat, suomen aika UTC+2)

**Vaihe 2 — CSV-luku ja tietolähteet (valmis).**
- Kulutustiedoston luku: puolipiste, desimaalipilkku, UTF-8-BOM, PT1H/PT15M,
  ERROR-rivit ohitetaan, EST kelpaa, kuukausirajaus paikallisen ajan mukaan
- Spot: Eleringin julkinen API (EUR/MWh veroton, UTC) -> verollinen c/kWh paikalliselle
  tunnille; ALV 24 % / 10 % (1.12.2022-30.4.2023) / 24 % / 25,5 % (1.9.2024-);
  varttitunnit keskiarvotetaan tunneiksi. Välimuistiin tallennetaan veroton EUR/MWh,
  joten ALV-muunnos tehdään vasta luettaessa.
  Ristiintarkistus aiempaan kuukausisarjaan (60 kk): 59/60 kk eroaa alle 0,05 c/kWh,
  2023-11 eroaa 0,17 c/kWh (2 %)
- Futuurit: Euronextin selvityshinnat, Suomen alue = järjestelmähinta + EPAD
  (NSBM+HLBM, NSBQ+HLBQ, NSBY+HLBY), käyrä 24 kk: kuukaudet -> neljännekset -> vuodet
- Oomi: oomi.fi:n tuotekortit (hinta, yksikkö, etiketti, kampanja) + CSV-tilannekuva
- Kiinteät: Energiaviraston hintahistoria (mukana toimitettu tiedosto; sivusto 403)
- Välimuisti `~/.cache/sahkosopimusneuvoja` (tai `SAHKOSOPIMUSNEUVOJA_CACHE`)

**Vaihe 4 — futuurimarkkinan hinta kulutukselle (valmis).**
- `sources/futures.py`: vuosisopimuksen hinta jaetaan kuukausille edellisen 12 kuukauden
  kausimuodolla (vuosihinta on vuosikeskiarvo), skaalattuna niin että keskiarvo säilyy;
  `ensure_curve()` lukee tämän päivän välimuistin, uusimman tallennetun käyrän tai hakee
  verkosta
- `forward.py`: kulutusvaikutuksen suhteellinen arvo kalenterikuukausittain (tammikuu =
  mitattujen tammikuiden keskiarvo) ja kolmiosainen hajotelma 24 kk horisontille:
  `A` markkinan keskihinta, `W` kausimuodolla painotettu, `W_t` ajoituksella painotettu
  (`W − A` = kausimuoto, `W_t − W` = ajoitus kuukauden sisällä)
- Käyttöliittymä: §1 kausiluonne (kulutetuin kuukausi, talvi/kesäosuudet, mittausvälin
  vaihdos), tuntijakauman pylväskaavio, §3 futuurihajotelma, kuvaaja (forward-viiva ja
  oman kulutuksen pylväät) ja avattava kuukausitaulukko

**Vaihe 3 — laskenta ja tulosten näyttö (valmis).**
- `analysis.py`: kulutusprofiili (kuukausiosuudet, keskimääräinen vuosi, keskimääräinen
  tuntijakauma), kulutusvaikutus kuukausittain (kulutuspainotettu hinta vs. kuukauden
  keskiarvo, vaatii vähintään 50 % tuntien hintapeiton), sopimusten hinnat kulutukselle
  (pörssi = painotettu hinta + marginaali, hybridi = perushinta + kulutusvaikutus,
  kiinteä = hinta, kausi = talvihinta + kesällä pörssi + marginaali) ja perusmaksut
  kampanjan ilmaisine kuukausineen
- `report.py`: kokoaa kulutustiedoston, välimuistin spot-hinnat ja Oomin tarjoukset
  JSON-tulokseksi (`period`, `profile`, `kulutusvaikutus`, `offers`, `notes`)
- Käyttöliittymä: `POST /analyysi` (paikallinen palvelin) ja tuloksen piirto
  (`app.js`): yhteenveto, kulutusprofiili kWh-palkkeineen, kuukausikohtainen
  kulutusvaikutus avattavassa taulukossa, sopimukset halvin ensin

Testit: `uv run --with pytest pytest -q` (tai `python3 -m pytest`, jos pytest on asennettu).

## Rakenne

```
sahkosopimusneuvoja/
  gui.py            paikallinen palvelin (127.0.0.1) ja staattisten tiedostojen jako
  collect.py        tietolähteiden haku komentoriviltä
  config.py         polut, ALV-historia, yksikkömuunnokset, kuukausiaput
  net.py            http_get (gzip, selainotsikot)
  consumption.py    Datahubin CSV-viennin luku ja kuukausisummat
  sources/
    spot.py         Elering day-ahead -> c/kWh paikalliselle tunnille
    futures.py      Euronext selvityshinnat -> Suomen alueen forward-käyrä
    oomi.py         oomi.fi:n tuotekortit ja tilannekuva
    fixed_offers.py Energiaviraston määräaikaisten hintahistoria
  data/seed/        Energiaviraston historia, Oomin tilannekuva
  analysis.py       kulutusprofiili, kulutusvaikutus, sopimusten hinnat
  forward.py        futuurimarkkinan hinta kulutukselle (A / W / W_t)
  report.py         analyysin kokoaminen JSON-tulokseksi
  web/
    index.html      sivu
    tyyli.css       ulkoasu
    app.js          tiedoston luku, ajanjakson oletukset, tuloksen piirto
tests/              pytest-testit (67)
pyproject.toml
```

## Periaatteet

- Ei riippuvuuksia: pelkkä standardikirjasto (Python 3.9+).
- Ei ulkoisia palveluja, ei seurantaa, ei evästeitä.
- Raha- ja hintaluvut Suomen käytännön mukaan (c/kWh sisältäen ALV).
- Jokainen luku on jäljitettävissä lähteeseen ja päivään (`as_of`).
