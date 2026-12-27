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


const SVGNS = "http://www.w3.org/2000/svg";

function svg(tag, attrs) {
  const el = document.createElementNS(SVGNS, tag);
  Object.entries(attrs || {}).forEach(([k, v]) => el.setAttribute(k, v));
  return el;
}

// Pylväs- ja viivakuvaaja: palkit (esim. kWh) vasemmalla asteikolla, viiva (esim. c/kWh)
// oikealla. `nimet` antaa x-akselin tekstin pisteelle; `harvennus` kertoo kuinka mones
// nimi näytetään.
function kuvaaja({ palkit, viiva, nimet, palkkiNimi, viivaNimi, harvennus = 1 }) {
  const W = 760, H = 250, ML = 52, MR = 52, MT = 22, MB = 30;
  const n = palkit.length;
  const piirto = svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "kuvaaja", role: "img" });
  const maxP = Math.max(...palkit, 0) || 1;
  const minV = Math.min(...viiva);
  const maxV = Math.max(...viiva);
  const span = maxV - minV || 1;
  const step = (W - ML - MR) / n;
  const x = (i) => ML + (i + 0.5) * step;
  const yPalkki = (v) => H - MB - (v / maxP) * (H - MT - MB);
  const yViiva = (v) =>
    H - MB - ((v - minV) / span) * (H - MT - MB) * 0.8 - (H - MT - MB) * 0.1;

  piirto.appendChild(svg("text", { x: 4, y: MT - 6 }));
  piirto.lastChild.textContent = palkkiNimi;
  const oikea = svg("text", { x: W - MR + 4, y: MT - 6 });
  oikea.textContent = viivaNimi;
  piirto.appendChild(oikea);

  const akseli = svg("line", { x1: ML, y1: H - MB, x2: W - MR, y2: H - MB, class: "akseli" });
  piirto.appendChild(akseli);

  palkit.forEach((arvo, i) => {
    const palkki = svg("rect", {
      x: x(i) - step * 0.32,
      y: yPalkki(arvo),
      width: step * 0.64,
      height: Math.max(0, H - MB - yPalkki(arvo)),
      class: "palkki",
    });
    palkki.appendChild(svg("title"));
    palkki.lastChild.textContent = nimet[i] + ": " + luku(arvo, 0) + " kWh";
    piirto.appendChild(palkki);
  });

  const viivaPolku = viiva
    .map((arvo, i) => (i === 0 ? "M" : "L") + x(i).toFixed(1) + " " + yViiva(arvo).toFixed(1))
    .join(" ");
  piirto.appendChild(svg("path", { d: viivaPolku, class: "viiva" }));

  nimet.forEach((nimi, i) => {
    if (i % harvennus !== 0) return;
    const teksti = svg("text", { x: x(i), y: H - MB + 16, "text-anchor": "middle" });
    teksti.textContent = nimi;
    piirto.appendChild(teksti);
  });
  return piirto;
}

function kayraKuvaaja(f) {
  const palkit = f.rows.map((r) => r.kwh);
  const viiva = f.rows.map((r) => r.price);
  const nimet = f.rows.map((r) => {
    const [vuosi, kuukausi] = r.month.split("-");
    return kuukausi + "/" + vuosi.slice(2);
  });
  return kuvaaja({
    palkit, viiva, nimet,
    palkkiNimi: "kWh/kk",
    viivaNimi: "c/kWh",
    harvennus: 3,
  });
}

function tuntiKuvaaja(hourly) {
  const piirto = svg("svg", { viewBox: "0 0 760 210", class: "kuvaaja", role: "img" });
  const W = 760, H = 210, ML = 40, MR = 12, MT = 16, MB = 28;
  const maxP = Math.max(...hourly) || 1;
  const step = (W - ML - MR) / 24;
  const y = (v) => H - MB - (v / maxP) * (H - MT - MB);
  const otsikko = svg("text", { x: 4, y: MT - 4 });
  otsikko.textContent = "kWh/h";
  piirto.appendChild(otsikko);
  piirto.appendChild(svg("line", { x1: ML, y1: H - MB, x2: W - MR, y2: H - MB, class: "akseli" }));
  hourly.forEach((arvo, h) => {
    const x = ML + (h + 0.5) * step;
    const palkki = svg("rect", {
      x: x - step * 0.34, y: y(arvo), width: step * 0.68,
      height: Math.max(0, H - MB - y(arvo)), class: "palkki",
    });
    palkki.appendChild(svg("title"));
    palkki.lastChild.textContent = "klo " + h + ": " + luku(arvo, 2) + " kWh";
    piirto.appendChild(palkki);
    if (h % 3 === 0) {
      const teksti = svg("text", { x: x, y: H - MB + 16, "text-anchor": "middle" });
      teksti.textContent = String(h);
      piirto.appendChild(teksti);
    }
  });
  return piirto;
}

function piirra(tulos) {
  const box = $("tulos");
  box.innerHTML = "";
  const period = tulos.period;
  const prof = tulos.profile;
  const kv = tulos.kulutusvaikutus;

  // --- yhteenveto ----------------------------------------------------------
  const yhteenveto = osio("Yhteenveto");
  yhteenveto.appendChild(solmu("p",
    "Ajanjakso " + period.start + " – " + period.end + " (" + period.months + " kuukautta), " +
    "kulutus yhteensä " + luku(period.kwh, 0) + " kWh. Keskimääräinen vuosi tästä jaksosta " +
    luku(prof.annual_kwh, 0) + " kWh."));
  yhteenveto.appendChild(solmu("p",
    "Kulutusvaikutus jaksolla " + etumerkki(kv.c_kwh) + " c/kWh (" +
    etumerkki(kv.percent, 1) + " %): kulutuksesi painottuu " +
    (kv.c_kwh < 0 ? "alemmille" : "korkeammille") + " tunneille kuin kuukauden keskihinta. " +
    "Pörssin kulutuspainotettu keskihinta ilman marginaalia oli " +
    luku(tulos.spot_reference_c_kwh) + " c/kWh."));
  tulos.notes.forEach((note) => yhteenveto.appendChild(solmu("p", note, "huom")));
  box.appendChild(yhteenveto);

  // --- 1. kulutusprofiili --------------------------------------------------
  const profiili = osio("1. Kulutusprofiili");
  const rivit = prof.shares.map((rivi) => [
    KUUKAUDET[rivi.month - 1],
    prosentti(rivi.share),
    luku(rivi.kwh, 0) + " kWh",
  ]);
  profiili.appendChild(taulukko(["Kuukausi", "Osuus vuodesta", "Keskikulutus"], rivit, "numerot"));
  profiili.appendChild(solmu("p",
    "Osuus kertoo, kuinka suuri osa keskimääräisestä vuodesta osuu kuukaudelle; " +
    "keskikulutus on saman kuukauden keskiarvo jakson kaikilta vuosilta. " +
    "Kausiluonne on " + prof.style + ": kulutetuin kuukausi on " +
    KUUKAUDET[prof.peak_month - 1] + " (" + prosentti(prof.peak_share) +
    ", tasainen vuosi olisi 8,3 %). Marras–maaliskuu " + prosentti(prof.winter_share) +
    ", touko–syyskuu " + prosentti(prof.summer_share) + ".", "huom"));
  if (prof.resolution_switch) {
    profiili.appendChild(solmu("p",
      "Mittausväli vaihtui " + prof.resolution_switch +
      "; kulutusvaikutus lasketaan kullekin lukemalle sen omalla hinnalla.", "huom"));
  }
  profiili.appendChild(solmu("p",
    "Keskimääräinen kulutus vuorokauden tunneittain (kWh tunnissa, keskiarvo jakson " +
    "kaikilta päiviltä):", "selite"));
  profiili.appendChild(tuntiKuvaaja(prof.hourly));
  box.appendChild(profiili);

  // --- 2. kulutusvaikutus kuukausittain ------------------------------------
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
  vaikutus.appendChild(solmu("p",
    "Kuukauden keskiarvo on kuukauden kaikkien tuntihintojen yksinkertainen keskiarvo; " +
    "oma keskihinta on se, mitä mitattu kulutuksesi todella maksoi niillä hinnoilla. " +
    "Ero on kulutusvaikutus.", "huom"));
  box.appendChild(vaikutus);

  // --- 3. futuurimarkkinan hinta -------------------------------------------
  const forward = tulos.forward;
  if (forward) {
    box.appendChild(forwardOsio(forward));
  } else {
    const eiFutuuria = osio("3. Mitä futuurimarkkina tarkoittaa kulutuksellesi");
    eiFutuuria.appendChild(solmu("p",
      "Futuurikäyrää ei tällä kertaa saatu, joten tätä kohtaa ei laskettu.", "huom"));
    box.appendChild(eiFutuuria);
  }

  // --- 4. sopimukset -------------------------------------------------------
  const sopimukset = osio("4. Sopimusten hinnat kulutuksellesi (toteutunut jakso)");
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
    "Energia on sopimuksen keskihinta sinun kulutuspainollasi; yhteensä sisältää myös " +
    "perusmaksut kampanja huomioiden. " +
    (tulos.offers_fetched ? "Oomin hinnat haettu " + tulos.offers_fetched + ". " : "") +
    "Tämä vertailu laskee sopimukset toteutuneilla spot-hinnoilla, joten se ei ennusta " +
    "tulevaa; futuurimarkkinan hinta on kohdassa 3.", "huom"));
  box.appendChild(sopimukset);
}

function forwardOsio(f) {
  const osio3 = osio("3. Mitä futuurimarkkina tarkoittaa kulutuksellesi");
  osio3.appendChild(solmu("p",
    "Futuurikäyrä on markkinan hinta tälle hetkelle: selvityspäivä " + f.as_of +
    ". Käyrä kattaa " + f.months + " kuukautta (" + f.start + " – " + f.end +
    "). Näin luku lasketaan:"));

  const askeleet = document.createElement("ol");
  askeleet.className = "askeleet";
  [
    "Jokaiselle horisontin kuukaudelle otetaan sen kuukauden forward-hinta. " +
      "Euronext noteeraa lähimmät kuukaudet erikseen, sitten vuosineljännekset ja " +
      "vuodet; vuosineljänneksen hinta on sama kaikilla sen kolmella kuukaudella ja " +
      "vuosisopimuksen vuosikeskiarvo on jaettu kuukausille edellisen 12 kuukauden " +
      "kausimuodolla.",
    "Hinta kerrotaan sinun keskikulutuksellasi kyseisessä kalenterikuukaudessa " +
      "(kWh/kk) — ja lisäksi kyseisen kalenterikuukauden suhteellisella " +
      "kulutusvaikutuksella (1 + kv), joka on laskettu kohdasta 2: esimerkiksi tammikuu " +
      "kertoo, kuinka paljon tammikuun hinta laskee tai nousee, kun kulutus painottuu " +
      "tammikuun halpoihin tai kalliisiin tunteihin.",
    "Summa jaetaan horisontin kulutuksella. Tulos on keskihinta, jonka markkina pyytää " +
      "juuri sinun kulutuksestasi ennen myyjän marginaalia.",
  ].forEach((teksti) => askeleet.appendChild(solmu("li", teksti)));
  osio3.appendChild(askeleet);

  const kaava = solmu("div",
    "W_t = Σ (p_k × q_k × (1 + r_k)) / Σ q_k\n" +
    "  p_k = kuukauden k forward-hinta (c/kWh, ALV mukana)\n" +
    "  q_k = sinun keskikulutuksesi kalenterikuukaudessa (kWh/kk)\n" +
    "  r_k = kalenterikuukauden suhteellinen kulutusvaikutus (kv ÷ keskihinta)",
    "kaava");
  osio3.appendChild(kaava);

  const rivit = [
    ["Markkinan keskihinta — ei painoja, ei ajoitusta", luku(f.unweighted, 2) + " c/kWh"],
    ["Sinun kuukautesi (kausimuoto)", etumerkki(f.seasonality) + " c/kWh"],
    ["Ajoitus kuukauden sisällä (suhteellinen kv)", etumerkki(f.timing) + " c/kWh"],
  ];
  const taulu = taulukko(["", "c/kWh"], rivit, "numerot");
  const viimeinen = document.createElement("tr");
  viimeinen.appendChild(solmu("td", "Keskihinta kulutuksellesi"));
  const arvo = document.createElement("td");
  arvo.appendChild(solmu("strong", luku(f.with_timing, 2) + " c/kWh"));
  viimeinen.appendChild(arvo);
  taulu.querySelector("tbody").appendChild(viimeinen);
  osio3.appendChild(taulu);

  osio3.appendChild(solmu("p",
    (f.seasonality > 0.15
      ? "Kulutat painotetusti kalliisiin kuukausiin: kausimuotosi nostaa keskihintaa " +
        etumerkki(f.seasonality) + " c/kWh markkinan tasaisesta keskiarvosta."
      : f.seasonality < -0.15
        ? "Kulutat painotetusti halpoihin kuukausiin: kausimuotosi laskee keskihintaa " +
          etumerkki(f.seasonality) + " c/kWh markkinan tasaisesta keskiarvosta."
        : "Kulutuksesi on jakautunut vuodelle melko tasaisesti, joten kausimuoto ei " +
          "juuri muuta markkinan keskihintaa.") +
    (f.timing < -0.05
      ? " Ajoituksesi kuukauden sisällä laskee hintaa edelleen " + luku(-f.timing, 2) +
        " c/kWh, koska kulutat kuukauden keskimääräistä halvempina tunteina."
      : f.timing > 0.05
        ? " Ajoituksesi kuukauden sisällä nostaa hintaa " + luku(f.timing, 2) +
          " c/kWh, koska kulutat kuukauden keskimääräistä kalliimpina tunteina."
        : " Ajoituksesi kuukauden sisällä on lähellä keskimääräistä.")));
  osio3.appendChild(solmu("p",
    "Pörssisopimuksessa tähän lisätään myyjän marginaali (c/kWh) ja perusmaksu; " +
    "kiinteähintaisessa sopimuksessa kulutusvaikutus ei ole mukana lainkaan, koska hinta " +
    "on kiinteä.", "huom"));
  osio3.appendChild(solmu("p",
    "Viiva on forward-hinta, harmaat pylväät sinun keskikulutuksesi kalenterikuukausittain:",
    "selite"));
  osio3.appendChild(kayraKuvaaja(f));

  const tiedot = document.createElement("details");
  tiedot.appendChild(solmu("summary", "Näytä kuukausikohtaiset luvut (" + f.months + " kuukautta)"));
  const rivit2 = f.rows.map((r) => [
    r.month,
    luku(r.price, 2) + " c/kWh",
    r.kind === "month" ? "kuukausi" : r.kind === "quarter" ? "vuosineljännes" : "vuosi",
    luku(r.kwh, 0) + " kWh",
    etumerkki(r.relative * 100, 1) + " %",
    luku(r.price_with_timing, 2) + " c/kWh",
  ]);
  tiedot.appendChild(taulukko(
    ["Kuukausi", "Forward", "Sopimustyyppi", "Kulutuksesi", "Suht. kv",
     "Hinta ajoituksella"], rivit2, "numerot"));
  osio3.appendChild(tiedot);

  const huomiot = [];
  const kinds = {};
  f.rows.forEach((r) => { kinds[r.kind] = (kinds[r.kind] || 0) + 1; });
  if (kinds.year) {
    huomiot.push("Vuosisopimusten hinnat on jaettu kuukausille edellisen vuoden kausimuodolla, " +
      "koska vuosihinta on vuosikeskiarvo.");
  }
  if (kinds.quarter) {
    huomiot.push("Vuosineljännessopimuksen hinta on sama neljänneksen kaikilla kuukausilla.");
  }
  const havainnot = Object.values(f.observations);
  huomiot.push("Suhteellinen kulutusvaikutus on laskettu " +
    Math.min(...havainnot) + "–" + Math.max(...havainnot) +
    " mitatusta kuukaudesta kutakin kalenterikuukautta kohti.");
  huomiot.forEach((teksti) => osio3.appendChild(solmu("p", teksti, "huom")));
  return osio3;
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
