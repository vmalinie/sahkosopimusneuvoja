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
```

## Tila

**Vaihe 1 — käyttöliittymä (valmis).**
- Kulutustiedosto (Datahubin CSV) ja tiedostonimi + rivimäärä
- Ajanjakso: oletus tammikuu 2024 – viimeisin täysi kuukausi; käyttäjä voi valita
  alun ja lopun kuukausivalitsimilla
- Viimeisin täysi kuukausi luetaan tiedostosta (UTC-aikaleimat, suomen aika UTC+2)

**Seuraavaksi:** laskenta (kulutusprofiili, sopimusten hinnat, vertailu). Painike
kertoo toistaiseksi, ettei analyysi ole vielä käytössä.

## Rakenne

```
sahkosopimusneuvoja/
  gui.py            paikallinen palvelin (127.0.0.1) ja staattisten tiedostojen jako
  __main__.py
  web/
    index.html      sivu
    tyyli.css       ulkoasu
    app.js          tiedoston luku, ajanjakson oletukset
pyproject.toml
```

## Periaatteet

- Ei riippuvuuksia: pelkkä standardikirjasto (Python 3.9+).
- Ei ulkoisia palveluja, ei seurantaa, ei evästeitä.
- Raha- ja hintaluvut Suomen käytännön mukaan (c/kWh sisältäen ALV).
