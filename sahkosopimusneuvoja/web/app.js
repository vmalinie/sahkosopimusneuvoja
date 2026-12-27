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

// Valkoinen kuvaajakortti: otsikko, alaotsikko, kuvaaja ja halutessa alateksti.
function kuvaajakortti(otsikko, alaotsikko, piirto, alateksti) {
  const kortti = solmu("div", null, "kortti");
  if (otsikko) kortti.appendChild(solmu("h3", otsikko));
  if (alaotsikko) kortti.appendChild(solmu("p", alaotsikko, "kortti-ala"));
  kortti.appendChild(piirto);
  if (alateksti) kortti.appendChild(solmu("p", alateksti, "kortti-ala"));
  return kortti;
}

function viivaPolku(x, y, arvot) {
  return arvot
    .map((v, i) => (i === 0 ? "M" : "L") + x(i).toFixed(1) + " " + y(v).toFixed(1))
    .join(" ");
}

// --- kuvaaja 1: keskimääräinen tuntikulutus ---------------------------------

function tuntiKuvaaja(hourly) {
  const W = 760, H = 250, ML = 42, MR = 16, MT = 16, MB = 40;
  const maxV = Math.max(...hourly);
  const askel = Math.max(0.5, Math.ceil((maxV / 4) * 2) / 2);
  const top = Math.ceil(maxV / askel) * askel;
  const plotH = H - MT - MB;
  const y = (v) => MT + plotH * (1 - v / top);
  const slot = (W - ML - MR) / 24;
  const x = (i) => ML + (i + 0.5) * slot;
  const piirto = svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "kuvaaja", role: "img" });

  for (let v = 0; v <= top + 1e-9; v += askel) {
    piirto.appendChild(svg("line", { x1: ML, x2: W - MR, y1: y(v), y2: y(v), class: "ruudukko" }));
    const label = svg("text", { x: ML - 6, y: y(v) + 4, "text-anchor": "end" });
    label.textContent = luku(v, 1);
    piirto.appendChild(label);
  }
  piirto.appendChild(svg("line", { x1: ML, x2: W - MR, y1: y(0), y2: y(0), class: "akseli" }));

  hourly.forEach((arvo, h) => {
    const palkki = svg("rect", {
      x: x(h) - slot * 0.36, y: y(arvo), width: slot * 0.72,
      height: Math.max(0, y(0) - y(arvo)), class: "palkki",
    });
    palkki.appendChild(svg("title"));
    palkki.lastChild.textContent = "klo " + String(h).padStart(2, "0") + ": " + luku(arvo, 2) + " kWh";
    piirto.appendChild(palkki);
    const label = svg("text", { x: x(h), y: H - MB + 16, "text-anchor": "middle" });
    label.textContent = String(h).padStart(2, "0");
    piirto.appendChild(label);
  });
  const akseliNimi = svg("text", { x: (ML + W - MR) / 2, y: H - 6, "text-anchor": "middle" });
  akseliNimi.textContent = "vuorokauden tunti · keskimääräinen kWh tunnissa";
  piirto.appendChild(akseliNimi);

  return kuvaajakortti(
    "Keskimääräinen tuntikulutus",
    "keskimääräinen kWh, jonka kulutat vuorokauden kullakin tunnilla koko ajanjaksolta",
    piirto
  );
}

// --- kuvaaja 2: forward-käyrä ja oma kulutus --------------------------------

function kayraKuvaaja(f, viitteet) {
  const rows = f.rows;
  const W = 800, H = 350, ML = 44, MR = 150, MT = 24, MB = 78;
  const n = rows.length;
  const hinnat = rows.map((r) => r.price).concat((viitteet || []).map((v) => v.hinta));
  const korkein = Math.max(...hinnat);
  const askel = korkein > 20 ? 10 : 5;
  const top = Math.ceil(korkein / askel) * askel;
  const plotH = H - MT - MB;
  const y = (v) => MT + plotH * (1 - v / top);
  const slot = (W - ML - MR) / n;
  const x = (i) => ML + (i + 0.5) * slot;
  const maxKwh = Math.max(...rows.map((r) => r.kwh)) || 1;
  const yPalkki = (v) => MT + plotH * (1 - (0.86 * v) / maxKwh);
  const piirto = svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "kuvaaja", role: "img" });

  for (let v = 0; v <= top + 1e-9; v += askel) {
    piirto.appendChild(svg("line", { x1: ML, x2: W - MR, y1: y(v), y2: y(v), class: "ruudukko" }));
    const label = svg("text", { x: ML - 6, y: y(v) + 4, "text-anchor": "end" });
    label.textContent = luku(v, 0);
    piirto.appendChild(label);
  }
  piirto.appendChild(svg("line", { x1: ML, x2: W - MR, y1: y(0), y2: y(0), class: "akseli" }));

  rows.forEach((r, i) => {
    const palkki = svg("rect", {
      x: x(i) - slot * 0.34, y: yPalkki(r.kwh), width: slot * 0.68,
      height: Math.max(0, y(0) - yPalkki(r.kwh)), class: "palkki-harmaa",
    });
    palkki.appendChild(svg("title"));
    palkki.lastChild.textContent = r.month + ": " + luku(r.kwh, 0) + " kWh";
    piirto.appendChild(palkki);
  });

  const viitetekstit = [];
  (viitteet || []).forEach((viite) => {
    piirto.appendChild(svg("line", {
      x1: ML, x2: W - MR, y1: y(viite.hinta), y2: y(viite.hinta),
      class: "viite", stroke: viite.vari,
    }));
    viitetekstit.push({ y: y(viite.hinta), nimi: viite.nimi, vari: viite.vari });
  });
  // Lähekkäiset viivat: työnnetään tekstit erilleen ja yhdistetään viivaan.
  viitetekstit.sort((a, b) => a.y - b.y);
  let viimeinenY = -Infinity;
  viitetekstit.forEach((rivi) => {
    const tyonnetty = Math.max(rivi.y, viimeinenY + 16);
    viimeinenY = tyonnetty;
    if (Math.abs(tyonnetty - rivi.y) > 2) {
      piirto.appendChild(svg("line", {
        x1: W - MR + 2, x2: W - MR + 6, y1: rivi.y, y2: tyonnetty - 4,
        class: "viite", stroke: rivi.vari,
      }));
    }
    const teksti = svg("text", { x: W - MR + 8, y: tyonnetty + 4, fill: rivi.vari });
    teksti.textContent = rivi.nimi;
    piirto.appendChild(teksti);
  });

  piirto.appendChild(svg("path", {
    d: viivaPolku(x, y, rows.map((r) => r.price)), class: "viiva",
  }));
  rows.forEach((r, i) => {
    const piste = svg("circle", { cx: x(i), cy: y(r.price), r: 3, class: "piste" });
    piste.appendChild(svg("title"));
    piste.lastChild.textContent = r.month + ": " + luku(r.price, 2) + " c/kWh";
    piirto.appendChild(piste);
    // Vain huiput, pohjat ja päätepisteet numeroidaan, etteivät luvut peitä toisiaan.
    const edellinen = rows[i - 1];
    const seuraava = rows[i + 1];
    const nousu = edellinen ? Math.sign(r.price - edellinen.price) : 0;
    const lasku = seuraava ? Math.sign(seuraava.price - r.price) : 0;
    // Numeroidaan vain kohdat, joissa liike pysähtyy (tai vaihtaa suuntaa).
    if (i !== 0 && !(nousu !== 0 && lasku !== nousu)) return;
    const teksti = svg("text", {
      x: x(i), y: y(r.price) - 9, "text-anchor": "middle", class: "pisteluku",
    });
    teksti.textContent = luku(r.price, 1);
    piirto.appendChild(teksti);
  });

  rows.forEach((r, i) => {
    if (i % 2 !== 0) return;
    const teksti = svg("text", {
      x: x(i), y: H - MB + 18, "text-anchor": "end",
      transform: `rotate(-35 ${x(i)} ${H - MB + 18})`,
    });
    teksti.textContent = r.month;
    piirto.appendChild(teksti);
  });

  return kuvaajakortti(
    "Käyrä, jota kulutuksesi hinnoitellaan vasten",
    "viiva on markkinahinta; harmaat pylväät oma kulutuksesi",
    piirto,
    "viiva: kuukauden forward-hinta, c/kWh sis. ALV · pylväät: keskikulutuksesi kuukaudessa"
  );
}

// --- 1. kulutusprofiili ------------------------------------------------------

function kuukausitaulukko(prof) {
  const byMonth = {};
  prof.shares.forEach((s) => { byMonth[s.month] = s; });
  const otsikot = ["Kuukausi"];
  for (let m = 1; m <= 12; m++) otsikot.push(String(m).padStart(2, "0"));
  const osuudet = ["Osuus vuodesta"];
  const kwh = ["Keskikulutus, kWh"];
  for (let m = 1; m <= 12; m++) {
    const s = byMonth[m];
    osuudet.push(s ? prosentti(s.share) : "–");
    kwh.push(s ? luku(s.kwh, 0) : "–");
  }
  return taulukko(otsikot, [osuudet, kwh], "kuukaudet");
}

function kulutusprofiiliOsio(tulos) {
  const prof = tulos.profile;
  const kv = tulos.kulutusvaikutus;
  const osio1 = osio("1. Kulutusprofiili");

  osio1.appendChild(kuukausitaulukko(prof));
  osio1.appendChild(tuntiKuvaaja(prof.hourly));
  osio1.appendChild(solmu("p",
    "Kausiluonne on " + prof.style + ": kulutetuin kuukausi on " +
    KUUKAUDET[prof.peak_month - 1] + " (" + prosentti(prof.peak_share) +
    ", tasainen vuosi olisi 8,3 %). Marras–maaliskuu " + prosentti(prof.winter_share) +
    ", touko–syyskuu " + prosentti(prof.summer_share) + ". Osuus kertoo, kuinka suuri osa " +
    "keskimääräisestä vuodesta osuu kuukaudelle; keskikulutus on saman kuukauden keskiarvo " +
    "jakson kaikilta vuosilta.", "huom"));

  osio1.appendChild(solmu("p",
    "Kulutusvaikutus koko ajanjaksolta, tunti tunnilta mitattuna:", "selite"));
  const rivi = [
    luku(tulos.spot_reference_c_kwh, 2) + " c/kWh",
    luku(tulos.own_average_c_kwh, 2) + " c/kWh",
    etumerkki(kv.c_kwh, 2) + " c/kWh",
    etumerkki(kv.percent, 1) + " %",
  ];
  osio1.appendChild(taulukko(
    ["Pörssin keskihinta", "Oma keskihinta", "Kulutusvaikutus", "Suhteellinen kulutusvaikutus"],
    [rivi], "numerot"));
  return osio1;
}

// --- 2. kulutusvaikutus kuukausittain ---------------------------------------

function kulutusvaikutusOsio(tulos) {
  const kv = tulos.kulutusvaikutus;
  const osio2 = osio("2. Kulutusvaikutus kuukausittain");
  const yksityiskohdat = document.createElement("details");
  yksityiskohdat.appendChild(solmu("summary",
    "Näytä kuukausikohtaiset luvut (" + kv.months.length + " kuukautta)"));
  const rivit = kv.months.map((m) => [
    m.month,
    luku(m.kwh, 0) + " kWh",
    luku(m.weighted, 2) + " c/kWh",
    luku(m.simple, 2) + " c/kWh",
    etumerkki(m.kv, 2) + " c/kWh",
  ]);
  yksityiskohdat.appendChild(taulukko(
    ["Kuukausi", "Kulutus", "Oma keskihinta", "Kuukauden keskiarvo", "Kulutusvaikutus"],
    rivit, "numerot"));
  osio2.appendChild(yksityiskohdat);
  osio2.appendChild(solmu("p",
    "Kuukauden keskiarvo on kuukauden kaikkien tuntihintojen yksinkertainen keskiarvo; " +
    "oma keskihinta on se, mitä mitattu kulutuksesi todella maksoi niillä hinnoilla. " +
    "Ero on kulutusvaikutus.", "huom"));
  return osio2;
}

// --- 3. futuurimarkkinan hinta ----------------------------------------------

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

  const havainnot = Object.values(f.observations);
  osio3.appendChild(solmu("p",
    "Suhteellinen kulutusvaikutus on laskettu " + Math.min(...havainnot) + "–" +
    Math.max(...havainnot) + " mitatusta kuukaudesta kutakin kalenterikuukautta kohti. " +
    "Vuosisopimusten hinnat on jaettu kuukausille edellisen vuoden kausimuodolla, koska " +
    "vuosihinta on vuosikeskiarvo; vuosineljännessopimuksen hinta on sama neljänneksen " +
    "kaikilla kuukausilla.", "huom"));
  return osio3;
}

// --- 4. tarjoukset futuurihorisontilla --------------------------------------

const VIITEVÄRIT = { hybridi: "#7a4fbf", kiintea: "#2e8b57", kausi: "#c07a2e" };

function tarjousHinta(o) {
  return o.kind === "spot" ? "spot + " + luku(o.price, 2) : luku(o.price, 2);
}

function tarjouksetOsio(tulos) {
  const fo = tulos.forward_offers;
  const osio4 = osio("4. Tarjoukset hinnoiteltuna kulutuksellesi");
  if (!fo.offers.length) {
    osio4.appendChild(solmu("p",
      "Tarjouksia ei voitu hinnoitella futuurihorisontille.", "huom"));
    return osio4;
  }

  const rivit = fo.offers.map((o, i) => {
    const nimi = solmu("span", o.name + (o.campaign ? " (" + o.campaign + ")" : ""));
    if (i === 0) nimi.className = "halvin";
    return [
      nimi,
      tarjousHinta(o),
      luku(o.base_fees_eur, 0) + " €",
      luku(o.effective_c_kwh, 2) + " c/kWh",
      o.months + " kk",
      luku(o.total_eur, 0) + " €",
      o.vs_spot_eur === null ? "—" : etumerkki(o.vs_spot_eur, 0) + " €",
    ];
  });
  osio4.appendChild(taulukko(
    ["Tarjous", "Hinta c/kWh", "Perusmaksut", "Tehollinen c/kWh", "Kesto", "Kustannus",
     "Ero pörssiin"], rivit, "numerot"));

  if (fo.breakeven) {
    const p = solmu("p", "Kiinteähintaiset sopimukset voittavat pörssin, kun keskimääräinen " +
      "pörssihinta ylittää ");
    p.appendChild(solmu("strong", luku(fo.breakeven.price, 2) + " c/kWh"));
    p.appendChild(document.createTextNode(" (" + fo.breakeven.offer + ")."));
    osio4.appendChild(p);
  }

  osio4.appendChild(solmu("p", "Perusmaksut sellaisenaan:", "selite"));
  const lista = document.createElement("ul");
  lista.className = "perusmaksut";
  fo.offers.forEach((o) => {
    const li = document.createElement("li");
    li.appendChild(document.createTextNode(o.name + ": "));
    const alku = o.free_months > 0 ? 0 : o.base_fee;
    li.appendChild(solmu("strong", luku(alku, 2) + " €/kk"));
    if (o.free_months > 0) {
      li.appendChild(document.createTextNode(" " + o.free_months + " kk, sitten "));
      li.appendChild(solmu("strong", luku(o.base_fee, 2) + " €/kk"));
    }
    li.appendChild(document.createTextNode(" → " + luku(o.base_fees_eur, 0) + " € " +
      o.months + " kuukaudessa"));
    lista.appendChild(li);
  });
  osio4.appendChild(lista);

  osio4.appendChild(solmu("p",
    "Tehollinen hinta sisältää kulutusvaikutuksen (1 + kv) ja pörssisopimuksessa " +
    "marginaalin; kiinteässä hinnassa kulutusvaikutusta ei ole. Kustannus sisältää " +
    "perusmaksut kampanja huomioiden. Ero pörssiin vertaa samanpituiseen jaksoon " +
    "pörssisopimuksella. Hajontalukuihin (kohta 7) käytetään vuosivaihtelua σ = " +
    luku(fo.sigma, 2) + ".", "huom"));
  return osio4;
}

// --- 5. tarjoukset toteutuneella jaksolla -----------------------------------

function toteutuneetOsio(tulos) {
  const osio5 = osio("5. Oomi-tarjousten hinnat toteutuneella jaksolla");
  const rivit = tulos.offers.map((o, i) => {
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
  osio5.appendChild(taulukko(
    ["Sopimus", "Tyyppi", "Energia", "Perusmaksut", "Yhteensä"], rivit, "numerot"));
  osio5.appendChild(solmu("p",
    "Energia on sopimuksen keskihinta sinun kulutuspainollasi; yhteensä sisältää myös " +
    "perusmaksut kampanja huomioiden. " +
    (tulos.offers_fetched ? "Oomin hinnat haettu " + tulos.offers_fetched + ". " : "") +
    "Tämä vertailu laskee sopimukset toteutuneilla spot-hinnoilla, joten se ei ennusta " +
    "tulevaa; futuurimarkkinan hinta on kohdassa 3 ja tarjoukset siitä kohdassa 4.", "huom"));
  return osio5;
}

// --- 6. sama päätös menneisyydessä ------------------------------------------

function paatosTaulukko(rivit) {
  const solut = rivit.map((r) => {
    const voittaja = solmu("span", r.winner === "hybrid" ? "hybridi"
      : r.winner === "spot" ? "pörssi" : "kiinteä");
    if (r.winner === "hybrid") voittaja.className = "halvin";
    return [
      r.start,
      luku(r.fixed_price, 2),
      String(r.months),
      luku(r.spot_eur, 0) + " €",
      luku(r.hybrid_eur, 0) + " €",
      luku(r.fixed_eur, 0) + " €",
      voittaja,
    ];
  });
  return taulukko(["Päätös", "2 v kiinteä silloin", "Kk", "Pörssi", "Hybridi", "Kiinteä",
    "Voittaja"], solut, "numerot");
}

function menneisyysOsio(tulos) {
  const h = tulos.history;
  const osio6 = osio("6. Sama päätös menneisyydessä");
  if (!h.quarterly.length && !h.monthly.length) {
    osio6.appendChild(solmu("p",
      "Menneitä päätöksiä ei voitu laskea: hintahistoriaa tai toteutuneita pörssihintoja " +
      "ei ollut tarpeeksi.", "huom"));
    return osio6;
  }
  osio6.appendChild(solmu("p",
    "Mitä kukin valinta olisi maksanut sitä seuranneina kuukausina: päätöshetken 2 vuoden " +
    "kiinteä hinta Energiaviraston hintatilastosta kulutusluokassa " + h.class +
    ", oma mitattu kulutuksesi, ja hybridi hinnoiteltuna tuolla kiinteällä hinnalla − " +
    luku(h.hybrid_discount, 1) + " c/kWh, kuten Oomi hinnoittelee Jousto 24 kk:n Kiinteä " +
    "24 kk:n alle."));
  osio6.appendChild(solmu("p",
    "Toteutuneet pörssihinnat ovat käytössä " + h.spot_end + " loppuun asti. Jokainen rivi kattaa " +
    "enintään 24 kuukautta, lyhennettynä sieltä mihin data riittää — Kk-sarake kertoo " +
    "montako."));

  const lohkot = [
    ["Neljännesvuosittain — 48 kuukautta taakse 12 kuukauden taakse", h.quarterly,
     h.wins_quarterly],
    ["Kuukausittain — " + (h.monthly.length ? h.monthly[0].start + " – " +
      h.monthly[h.monthly.length - 1].start : "—"), h.monthly, h.wins_monthly],
  ];
  lohkot.forEach(([otsikko, rivit, voitot]) => {
    if (!rivit.length) return;
    osio6.appendChild(solmu("h3", otsikko, "alotsikko"));
    osio6.appendChild(paatosTaulukko(rivit));
    const summa = solmu("p", "Pörssi voitti ");
    summa.appendChild(solmu("strong", String(voitot.spot)));
    summa.appendChild(document.createTextNode(", hybridi "));
    summa.appendChild(solmu("strong", String(voitot.hybrid)));
    summa.appendChild(document.createTextNode(", kiinteä "));
    summa.appendChild(solmu("strong", String(voitot.fixed)));
    summa.appendChild(document.createTextNode(" / " + rivit.length + "."));
    osio6.appendChild(summa);
  });

  if (h.best && h.worst) {
    const paras = solmu("p", "Hybridin paras tapaus: voitti ");
    paras.appendChild(solmu("strong", luku(h.best.gain, 0) + " €"));
    paras.appendChild(document.createTextNode(" (päätös " + h.best.start + "). Huonoin: hävisi "));
    paras.appendChild(solmu("strong", luku(h.worst.gain, 0) + " €"));
    paras.appendChild(document.createTextNode(" (päätös " + h.worst.start + ")."));
    osio6.appendChild(paras);
  }
  return osio6;
}

// --- 7. suositus -------------------------------------------------------------

function suositusOsio(tulos) {
  const fo = tulos.forward_offers;
  const osio7 = osio("7. Suositus");
  if (!fo.offers.length) {
    osio7.appendChild(solmu("p", "Ei tarjouksia, joista suositusta voisi laskea.", "huom"));
    return osio7;
  }
  const spot = fo.offers.find((o) => o.kind === "spot");
  const voittaja = fo.offers.find((o) => o.name === fo.winner);
  const lista = document.createElement("ul");
  lista.className = "suositus";

  if (fo.stay_on_spot || !voittaja) {
    osio7.appendChild(solmu("p", "Pysy pörssisopimuksessa.", "suositusotsikko"));
    lista.appendChild(solmu("li",
      "Pörssisopimus maksaa kulutuksellasi noin " + luku(spot.effective_c_kwh, 2) +
      " c/kWh. Halvin kiinteähintainen tarjous on " +
      luku(Math.abs(fo.offers[0].vs_spot_eur || 0), 0) + " € kalliimpi " +
      fo.offers[0].months + " kuukaudessa."));
    lista.appendChild(solmu("li",
      "Pidä pörssisopimus ja käytä sähkö halpoina tunteina: se on arvokkaampaa kuin " +
      "sopimuksen vaihto."));
  } else {
    const nimi = voittaja.name;
    const h3 = solmu("p", null, "suositusotsikko");
    h3.appendChild(solmu("strong", "Ota " + nimi + "."));
    osio7.appendChild(h3);

    const ero = Math.abs(voittaja.vs_spot_eur || 0);
    const li1 = document.createElement("li");
    li1.appendChild(document.createTextNode("Se maksaa kulutuksellasi noin "));
    li1.appendChild(solmu("strong", luku(voittaja.effective_c_kwh, 2) + " c/kWh"));
    li1.appendChild(document.createTextNode(", kun pörssi maksaa "));
    li1.appendChild(solmu("strong", luku(spot.effective_c_kwh, 2) + " c/kWh"));
    li1.appendChild(document.createTextNode(" — ero "));
    li1.appendChild(solmu("strong", luku(ero, 0) + " €"));
    li1.appendChild(document.createTextNode(" " + voittaja.months + " kuukaudessa."));
    lista.appendChild(li1);

    if (voittaja.risk) {
      const k = voittaja.risk;
      const li2 = document.createElement("li");
      li2.appendChild(document.createTextNode("Se voittaa pörssin "));
      li2.appendChild(solmu("strong", luku(k.p_better * 100, 0) + " %:ssa"));
      li2.appendChild(document.createTextNode(
        " mallinnetuista tapauksista. Kun se häviää, mediaanitappio on noin " +
        luku(Math.abs(k.median), 0) + " €; parhaassa 5 %:ssa voitto on yli " +
        luku(Math.max(k.best5, 0), 0) + " €. Juuri tuota epäsymmetriaa sopimuksella " +
        "ostetaan."));
      lista.appendChild(li2);
      lista.appendChild(solmu("li",
        "Jos kaksi seuraavaa talvea ovat leutoja ja tuulisia, pörssi on todennäköisesti " +
        "halvempi. Jos jompikumpi talvi on kylmä ja tyyni, tämä sopimus säästää rahaa."));
    }

    if (ero < 150) {
      const huom = solmu("p",
        "Odotettu ero on pieni — alle 150 € kahdessa vuodessa — joten tämä ei ole " +
        "oikeastaan rahakysymys. Kysymys on siitä, haluatko maksaa hieman katon " +
        "pahimmasta tapauksesta vai ottaa halvemman keskiarvon ja riskin. Molemmat " +
        "vastaukset ovat perusteltuja.", "huom");
      osio7.appendChild(lista);
      osio7.appendChild(huom);
      return osio7;
    }
  }
  osio7.appendChild(lista);
  return osio7;
}

// --- koko tulos ---------------------------------------------------------------

function piirra(tulos) {
  const box = $("tulos");
  box.innerHTML = "";
  const period = tulos.period;
  const prof = tulos.profile;
  const res = prof.resolution;

  // --- yhteenveto ----------------------------------------------------------
  const yhteenveto = osio("Yhteenveto");
  yhteenveto.appendChild(solmu("p",
    "Ajanjakso " + period.start + " – " + period.end + " (" + period.months + " kuukautta), " +
    "kulutus yhteensä " + luku(period.kwh, 0) + " kWh. Keskimääräinen vuosi tästä jaksosta " +
    luku(prof.annual_kwh, 0) + " kWh. Laskettu summaamalla ajanjakson 12 kuukauden " +
    "keskimääräiset kulutukset alla olevasta taulukosta."));
  if (res && res.switch) {
    yhteenveto.appendChild(solmu("p",
      "Mittarisi siirtyy " + res.before_minutes + " minuutin lukemista " +
      res.after_minutes + " minuutin lukemiin " + res.switch + ". Kulutusvaikutus " +
      "lasketaan varttihintaisilla hinnoilla " + res.quarter_months + " kuukaudelle ja " +
      "tuntihintaisilla hinnoilla " + res.hour_months + " kuukaudelle."));
  }
  tulos.notes.forEach((note) => yhteenveto.appendChild(solmu("p", note, "huom")));
  box.appendChild(yhteenveto);

  box.appendChild(kulutusprofiiliOsio(tulos));
  box.appendChild(kulutusvaikutusOsio(tulos));

  const f = tulos.forward;
  if (f) {
    const osio3 = forwardOsio(f);
    const viitteet = tulos.forward_offers.offers
      .filter((o) => o.kind !== "spot")
      .slice(0, 2)
      .map((o) => ({ nimi: o.name + " " + luku(o.price, 2), hinta: o.price, vari: VIITEVÄRIT[o.kind] || "#555" }));
    osio3.appendChild(kayraKuvaaja(f, viitteet));
    box.appendChild(osio3);
  } else {
    const eiFutuuria = osio("3. Mitä futuurimarkkina tarkoittaa kulutuksellesi");
    eiFutuuria.appendChild(solmu("p",
      "Futuurikäyrää ei tällä kertaa saatu, joten tätä kohtaa ei laskettu.", "huom"));
    box.appendChild(eiFutuuria);
  }

  box.appendChild(tarjouksetOsio(tulos));
  box.appendChild(toteutuneetOsio(tulos));
  box.appendChild(menneisyysOsio(tulos));
  box.appendChild(suositusOsio(tulos));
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
