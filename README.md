# Sähkösopimusneuvoja

Selvittää, mitä sähkösopimus tulisi maksamaan **sinun** kulutuksellasi: pörssisähkö,
hybridisopimus ja kiinteähintainen sopimus rinnakkain, oman mitatun kulutuksen ja
markkinan hintojen pohjalta. Paikallinen web-käyttöliittymä: kulutustiedosto ei
poistu koneeltasi.

![Sähkösopimusneuvoja: kulutustiedosto, yhteenveto ja kulutusprofiili](docs/alku.png)

*Kuvassa on tekijän oma todellinen kulutus (noin 17 000 kWh/vuosi); itse tiedostoa ei
ole julkaistu.*

## Näin ajat sen

Vaatimukset: Python 3.9 tai uudempi. Asennettavia riippuvuuksia ei ole.

1. **Hae oma kulutustiedostosi.** Kirjaudu Fingrid Datahubiin
   ([oma.datahub.fi](https://oma.datahub.fi/)): Omat tiedot → Kulutustiedot →
   tallenna CSV-tiedostona. Datahubin vienti kelpaa sellaisenaan (puolipiste,
   desimaalipilkku, 60 tai 15 minuutin lukemat).
2. **Käynnistä käyttöliittymä** siinä kansiossa, johon latasit tämän projektin:

   ```bash
   python3 -m sahkosopimusneuvoja.gui
   ```

   Selain aukeaa osoitteeseen <http://127.0.0.1:8765>. `--port 9000` vaihtaa portin
   ja `--no-browser` jättää selaimen avaamatta.
3. **Valitse tiedosto ja paina Analysoi.** Ajanjakso on oletuksena tammikuu 2024 –
   viimeisin täysi kuukausi; voit valita sen itse.
4. **Lue raportti.** Se syntyy samaan sivuun, alla kerrotut kuusi osiota.

Hintatiedot (spot, futuurit) haetaan verkosta ja tallennetaan välimuistiin kansioon
`~/.cache/sahkosopimusneuvoja`; uudelleen ajettaessa ne luetaan välimuistista. Jos
verkkoa ei ole, käytetään uusinta tallennettua futuurikäyrää ja selvityspäivä näkyy
raportissa. Oomin tarjousten tilannekuva ja Energiaviraston hintahistoria tulevat
projektin mukana (`sahkosopimusneuvoja/data/seed/`).

## Mitä raportti näyttää

1. **Kulutusprofiili** – kulutuksesi kuukausittain ja keskimääräinen tuntikulutus
   (kWh tunnissa) sekä oma keskihintasi: pörssin keskihinta + kausimuoto + ajoitus.
2. **Kulutusvaikutus kuukausittain** – paljonko kulutustapasi nostaa tai laskee
   hintaa kunkin kuukauden sisällä (c/kWh ja %).
3. **Mitä futuurimarkkina tarkoittaa kulutuksellesi** – Euronextin selvityshinnat
   (järjestelmähinta + Suomen alue-ero) muunnettuna sinun kulutuksesi hinnaksi
   24 kuukaudelle eteenpäin.
4. **Tarjoukset hinnoiteltuna kulutuksellesi** – Oomin sopimustarjoukset samalle
   24 kuukauden jaksolle: hinta, perusmaksut kampanjoineen, tehollinen c/kWh,
   kustannus euroina ja ero pörssisopimukseen.
5. **Sama päätös menneisyydessä** – mitä pörssi, hybridi ja kiinteä sopimus olisivat
   maksaneet, jos päätös olisi tehty aiemmin (Energiaviraston 2 vuoden kiinteiden
   hintahistoria).
6. **Suositus** – halvin tarjous lukuineen ja lyhyt kuvaus hintariskistä.

<details open>
<summary>Koko raportti yhtenä kuvana</summary>

![Koko raportti: Sähkösopimusneuvoja kuusiosaisena](docs/nakyma.png)

</details>

## Tietosuoja

- Käyttöliittymä on paikallinen palvelin osoitteessa 127.0.0.1: tiedot eivät poistu
  koneelta.
- Kulutustiedostoa ei tallenneta eikä lähetetä eteenpäin.
- Ei evästeitä, ei seurantaa, ei ulkoisia skriptejä; kaaviot ovat omaa
  SVG-koodia.

## Lähteet ja menetelmät

| Tieto | Lähde |
|---|---|
| Kulutus | oma mittarointi, Fingrid Datahub (CSV-vienti) |
| Spot-hinnat | Nord Pool day-ahead, Eleringin julkinen API |
| Futuurihinnat | Euronextin selvityshinnat: järjestelmähinta NSB\* + Suomen alue-ero HLB\* |
| Sopimustarjoukset | oomi.fi:n tuotekortit (mukana tallennettu tilannekuva) |
| Määräaikaisten hintahistoria | Energiavirasto, 2 vuoden kiinteät hinnat, kulutusluokka L2 |

Miten luvut lasketaan, vaihe vaiheelta:
[sahkosopimusneuvoja/web/METHODS.txt](sahkosopimusneuvoja/web/METHODS.txt) – sama teksti
on sovelluksen Oheismateriaali-kortissa. Jokainen kurssi ja hinta on päivätty
(`as_of`), ja raha- ja hintaluvut ovat Suomen käytännön mukaan c/kWh sisältäen ALV.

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
  forward_offers.py tarjousten hinta horisontille, hintariski, suositus
  history.py        mitä pörssi, hybridi ja kiinteä olisivat maksaneet menneisyydessä
  report.py         analyysin kokoaminen JSON-tulokseksi
  web/
    index.html      sivu
    tyyli.css       ulkoasu
    app.js          tiedoston luku, ajanjakson oletukset, tuloksen piirto
    METHODS.txt     laskentamenetelmät
tests/              pytest-testit (86)
docs/               kuvakaappaukset README:tä varten
pyproject.toml
```

Testit: `uv run --with pytest pytest -q` (tai `python3 -m pytest`, jos pytest on
asennettu).

Komentoriviltä voi päivittää tietolähteet myös erikseen:

```bash
python3 -m sahkosopimusneuvoja.collect spot --alku 2023-01-01
python3 -m sahkosopimusneuvoja.collect futuurit
python3 -m sahkosopimusneuvoja.collect oomi
python3 -m sahkosopimusneuvoja.collect kiinteat
```

<details>
<summary>Kehitysvaiheet (työpäiväkirja)</summary>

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
- Futuurit: Euronextin selvityshinnat, Suomen alue = järjestelmähinta + EPAD
  (NSBM+HLBM, NSBQ+HLBQ, NSBY+HLBY), käyrä 24 kk: kuukaudet -> neljännekset -> vuodet
- Oomi: oomi.fi:n tuotekortit (hinta, yksikkö, etiketti, kampanja) + CSV-tilannekuva;
  12 kuukauden määräaikaiset ja Oomi Vakaa jätetään pois,
  vertailussa vain 24 kk määräaikaiset ja pörssisopimus
- Kiinteät: Energiaviraston hintahistoria (mukana toimitettu tiedosto; sivusto 403)
- Välimuisti `~/.cache/sahkosopimusneuvoja` (tai `SAHKOSOPIMUSNEUVOJA_CACHE`)

**Vaihe 3 — laskenta ja tulosten näyttö (valmis).**
- `analysis.py`: kulutusprofiili (kuukausiosuudet, keskimääräinen vuosi, keskimääräinen
  tuntijakauma), kulutusvaikutus kuukausittain (kulutuspainotettu hinta vs. kuukauden
  keskiarvo, vaatii vähintään 50 % tuntien hintapeiton), sopimusten hinnat kulutukselle
  (pörssi = painotettu hinta + marginaali, hybridi = perushinta + kulutusvaikutus,
  kiinteä = hinta) ja perusmaksut kampanjan ilmaisine kuukausineen
- `report.py`: kokoaa kulutustiedoston, välimuistin spot-hinnat ja Oomin tarjoukset
  JSON-tulokseksi (`period`, `profile`, `kulutusvaikutus`, `market_average_c_kwh`
  = pörssin tuntihintojen keskiarvo ilman painoja, `seasonal_average_c_kwh`
  = kuukausikeskiarvot kulutuspainoin, `spot_reference_c_kwh` = toteutunut
  kulutuspainotettu keskihinta, `offers`, `notes`); oma keskihinta =
  kausimuoto + kulutusvaikutus; futuurikäyrän huomautus kertoo sekä haun että
  selvityspäivän
- Käyttöliittymä: `POST /analyysi` (paikallinen palvelin) ja tuloksen piirto
  (`app.js`): yhteenveto, kulutusprofiili kWh-palkkeineen, kuukausikohtainen
  kulutusvaikutus avattavassa taulukossa, sopimukset halvin ensin

**Vaihe 4 — futuurimarkkinan hinta kulutukselle (valmis).**
- `sources/futures.py`: vuosisopimuksen hinta jaetaan kuukausille edellisen 12 kuukauden
  kausimuodolla (vuosihinta on vuosikeskiarvo), skaalattuna niin että keskiarvo säilyy;
  `ensure_curve()` lukee tämän päivän välimuistin tai hakee verkosta; jos haku epäonnistuu,
  se palaa uusimpaan tallennettuun käyrään huomautuksen kera
- `forward.py`: kulutusvaikutuksen suhteellinen arvo kalenterikuukausittain (tammikuu =
  mitattujen tammikuiden keskiarvo) ja kolmiosainen hajotelma 24 kk horisontille:
  `A` markkinan keskihinta, `W` kausimuodolla painotettu, `W_t` ajoituksella painotettu
  (`W − A` = kausimuoto, `W_t − W` = ajoitus kuukauden sisällä)
- Käyttöliittymä: §1 hintojen neljä riviä (pörssin keskihinta, kausimuoto, ajoitus,
  oma keskihinta), tuntijakauman pylväskaavio, §3 futuurihajotelma, kuvaaja
  (forward-viiva ja oman kulutuksen pylväät) ja avattava kuukausitaulukko

**Vaihe 5 — tarjoukset futuurihinnalla ja suositus (valmis).**
- `forward_offers.py`: jokainen Oomi-tarjous hinnoitellaan samalle horisontille kuin
  futuurikäyrä (pörssi = kuukauden hinta + kulutusvaikutus + marginaali,
  hybridi = kiinteä hinta + kulutusvaikutus, kiinteä = kiinteä hinta; kulutusvaikutus
  on c/kWh-lisäys, ei kerroin) sekä perusmaksut kampanja huomioiden; `vs_spot_eur`
  vertaa samanpituiseen pörssijaksoon
- `history.py`: sama päätös menneisyydessä – päätöshetken 2 vuoden kiinteä hinta
  Energiaviraston hintatilastosta aina kulutusluokassa L2, neljännesvuosittain
  36 kk taakse ja kuukausittain 11 kk taakse, hybridin alennus 0,8 c/kWh;
  `best` on hybridin paras voitto (None jos hybridi ei voittanut kertaakaan),
  `worst` suurin tappio
- Käyttöliittymä: yhteenveto (keskimääräinen vuosi taulukon kuukausikeskiarvoista ja
  mittausvälin vaihdos 60 -> 15 min), valkoiset kuvaajakortit (tuntijakauma Suomen
  oikealla kellonajalla kesäaika mukaan lukien, forward-käyrä ja oma kulutus),
  §2 kulutusvaikutus kuukausittain sekä c/kWh että prosentteina, §4 tarjousvertailu
  perusmaksuineen, §5 menneet päätökset, §6 suositus lukuineen

</details>

## Lisenssi

MIT – ks. [LICENSE](LICENSE).
