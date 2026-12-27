// Sähkösopimusneuvoja — käyttöliittymän logiikka.
// Tiedosto luetaan selaimessa ja lähetetään vain paikalliselle palvelimelle,
// joka laskee analyysin (report.py) ja palauttaa valmiin tuloksen.

const $ = (id) => document.getElementById(id);
const TUNNIT = 3600 * 1000;

const KUUKAUDET = ["tammikuu", "helmikuu", "maaliskuu", "huhtikuu", "toukokuu", "kesäkuu",
  "heinäkuu", "elokuu", "syyskuu", "lokakuu", "marraskuu", "joulukuu"];

const TYYPPINIMET = {
  spot: "Pörssisähkö + marginaali",
  hybridi: "Kiinteä + kulutusvaikutus",
  kiintea: "Kiinteä hinta",
  kausi: "Kausituote",
};

let tiedostoTeksti = null;

function kuukausi(date) {
  return String(date.getUTCFullYear()) + "-" +
         String(date.getUTCMonth() + 1).padStart(2, "0");
}

function edellinenKuukausi(aika) {
  return kuukausi(new Date(Date.UTC(aika.getUTCFullYear(), aika.getUTCMonth() - 1, 1)));
}

// Viimeisin täysi kuukausi, jonka CSV kattaa.
// Datahubin aikaleimat ovat UTC:tä; suomen aika on UTC+2 (kesäaikaa ei huomioida).
function viimeisinTaysiKuukausi(csv) {
  let viime = 0;
  const re = /(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2}))?Z/g;
  let m;
  while ((m = re.exec(csv)) !== null) {
    const t = Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], +(m[6] || 0)) + 2 * TUNNIT;
    if (t > viime) viime = t;
  }
  if (!viime) return null;
  const d = new Date(viime);
  const kuukaudenLoppu = Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 1);
  const taysi = viime + TUNNIT >= kuukaudenLoppu;      // lukema ulottuu kuukauden loppuun
  return kuukausi(taysi ? d : new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() - 1, 1)));
}

function naytaViesti(teksti, virhe = false) {
  const box = $("tulos");
  box.innerHTML = "";
  const div = document.createElement("div");
  div.className = "viesti" + (virhe ? " virhe" : "");
  div.textContent = teksti;
  box.appendChild(div);
}

// --- muotoilu ---------------------------------------------------------------

function luku(arvo, desimaaleja) {
  return arvo.toLocaleString("fi-FI", {
    minimumFractionDigits: desimaaleja,
    maximumFractionDigits: desimaaleja,
  });
}

function prosentti(arvo, desimaaleja = 1) {
  return luku(arvo * 100, desimaaleja) + " %";
}

function etumerkki(arvo, desimaaleja = 2) {
  return (arvo > 0 ? "+" : "") + luku(arvo, desimaaleja);
}

// --- tuloksen piirtäminen ---------------------------------------------------

function solmu(tag, teksti, className) {
  const el = document.createElement(tag);
  if (teksti !== undefined && teksti !== null) el.textContent = teksti;
  if (className) el.className = className;
  return el;
}

function osio(otsikko) {
  const section = solmu("section", null, "card tulos-osio");
  section.appendChild(solmu("h2", otsikko));
  return section;
}

function taulukko(otsikot, rivit, luokka) {
  const table = solmu("table", null, luokka);
  const thead = document.createElement("thead");
  const rivi = document.createElement("tr");
  otsikot.forEach((otsikko) => rivi.appendChild(solmu("th", otsikko)));
  thead.appendChild(rivi);
  table.appendChild(thead);
  const tbody = document.createElement("tbody");
  rivit.forEach((solut) => {
    const tr = document.createElement("tr");
    solut.forEach((solu) => {
      if (solu instanceof Node) {
        const td = document.createElement("td");
        td.appendChild(solu);
        tr.appendChild(td);
      } else {
        tr.appendChild(solmu("td", String(solu)));
      }
    });
    tbody.appendChild(tr);
  });
  table.appendChild(tbody);
  return table;
}

function piirra(tulos) {
  const box = $("tulos");
  box.innerHTML = "";
  const period = tulos.period;

  // Yhteenveto
  const yhteenveto = osio("Yhteenveto");
  yhteenveto.appendChild(solmu("p",
    "Ajanjakso " + period.start + " – " + period.end + " (" + period.months + " kuukautta), " +
    "kulutus yhteensä " + luku(period.kwh, 0) + " kWh. Keskimääräinen vuosi tästä jaksosta " +
    luku(tulos.profile.annual_kwh, 0) + " kWh."));
  const kv = tulos.kulutusvaikutus;
  yhteenveto.appendChild(solmu("p",
    "Kulutusvaikutus jaksolla " + etumerkki(kv.c_kwh) + " c/kWh (" +
    etumerkki(kv.percent, 1) + " %): kulutuksesi painottuu " +
    (kv.c_kwh < 0 ? "alemmille" : "korkeammille") + " tunneille kuin kuukauden keskihinta. " +
    "Pörssin kulutuspainotettu keskihinta ilman marginaalia oli " +
    luku(tulos.spot_reference_c_kwh) + " c/kWh."));
  tulos.notes.forEach((note) => yhteenveto.appendChild(solmu("p", note, "huom")));
  box.appendChild(yhteenveto);

  // 1. Kulutusprofiili
  const profiili = osio("1. Kulutusprofiili");
  const rivit = tulos.profile.shares.map((rivi) => [
    KUUKAUDET[rivi.month - 1],
    prosentti(rivi.share),
    luku(rivi.kwh, 0) + " kWh",
  ]);
  profiili.appendChild(taulukko(["Kuukausi", "Osuus vuodesta", "Keskikulutus"], rivit, "numerot"));
  profiili.appendChild(solmu("p",
    "Osuus kertoo, kuinka suuri osa keskimääräisestä vuodesta osuu kuukaudelle. " +
    "Keskikulutus on saman kuukauden keskiarvo jakson kaikilta vuosilta. " +
    "Keskimääräinen tuntijakauma: korkein tunti " +
    luku(Math.max(...tulos.profile.hourly), 2) + " kWh, matalin " +
    luku(Math.min(...tulos.profile.hourly), 2) + " kWh.", "huom"));
  box.appendChild(profiili);

  // 2. Kulutusvaikutus kuukausittain
  const vaikutus = osio("2. Kulutusvaikutus kuukausittain");
  const yksityiskohdat = document.createElement("details");
  yksityiskohdat.appendChild(solmu("summary",
    "Näytä kuukausikohtaiset luvut (" + kv.months.length + " kuukautta)"));
  const kvRivit = kv.months.map((m) => [
    m.month,
    luku(m.kwh, 0) + " kWh",
    luku(m.weighted, 2) + " c/kWh",
    luku(m.simple, 2) + " c/kWh",
    etumerkki(m.kv, 2) + " c/kWh",
  ]);
  yksityiskohdat.appendChild(taulukko(
    ["Kuukausi", "Kulutus", "Oma keskihinta", "Kuukauden keskiarvo", "Kulutusvaikutus"],
    kvRivit, "numerot"));
  vaikutus.appendChild(yksityiskohdat);
  box.appendChild(vaikutus);

  // 3. Sopimukset
  const sopimukset = osio("3. Sopimusten hinnat kulutuksellesi");
  const sopimusRivit = tulos.offers.map((o, i) => {
    const nimi = solmu("span", o.name + (o.campaign ? " (" + o.campaign + ")" : ""));
    if (i === 0) nimi.className = "halvin";
    return [
      nimi,
      TYYPPINIMET[o.kind] || o.kind,
      luku(o.energy_c_kwh, 2) + " c/kWh",
      luku(o.base_fees_eur, 2) + " €",
      luku(o.total_eur, 2) + " €",
    ];
  });
  sopimukset.appendChild(taulukko(
    ["Sopimus", "Tyyppi", "Energia", "Perusmaksut", "Yhteensä"], sopimusRivit, "numerot"));
  sopimukset.appendChild(solmu("p",
    "Energia on sopimuksen keskihinta sinun kulutuspainollasi; yhteensä sisältää myös perusmaksut " +
    "kampanja huomioiden. " +
    (tulos.offers_fetched ? "Oomin hinnat haettu " + tulos.offers_fetched + ". " : "") +
    "Pörssisopimuksen hinta lasketaan toteutuneilla spot-hinnoilla, joten se ei ennusta tulevaa.",
    "huom"));
  box.appendChild(sopimukset);
}

// --- tapahtumat -------------------------------------------------------------

$("loppu").value = edellinenKuukausi(new Date());

$("tiedosto").addEventListener("change", async () => {
  const f = $("tiedosto").files[0];
  $("tiedostotieto").textContent = "";
  tiedostoTeksti = null;
  if (!f) return;
  const teksti = await f.text();
  tiedostoTeksti = teksti;
  const riveja = teksti.split(/\r?\n/).filter((r) => r.trim()).length - 1;
  const taysi = viimeisinTaysiKuukausi(teksti);
  $("tiedostotieto").textContent = f.name + " · " + riveja.toLocaleString("fi-FI") + " riviä" +
    (taysi ? " · viimeisin täysi kuukausi " + taysi : "");
  if (taysi) {
    $("loppu").value = taysi;
    if ($("alku").value && $("loppu").value < $("alku").value) $("alku").value = "2024-01";
  }
});

$("lomake").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!tiedostoTeksti) {
    naytaViesti("Valitse ensin kulutustiedosto (CSV). Voit ladata omasi osoitteesta oma.datahub.fi.", true);
    return;
  }
  const alku = $("alku").value || "2024-01";
  const loppu = $("loppu").value;
  if (loppu && loppu < alku) {
    naytaViesti("Ajanjakson loppu on ennen alkua. Tarkista päivämäärät.", true);
    return;
  }
  const nappi = $("aja");
  nappi.disabled = true;
  naytaViesti("Lasketaan…");
  try {
    const vastaus = await fetch("/analyysi", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ csv: tiedostoTeksti, alku: alku, loppu: loppu || null }),
    });
    const data = await vastaus.json();
    if (!vastaus.ok) {
      naytaViesti(data.virhe || "Tuntematon virhe.", true);
      return;
    }
    piirra(data);
  } catch (virhe) {
    naytaViesti("Palvelin ei vastannut: " + virhe.message, true);
  } finally {
    nappi.disabled = false;
  }
});
