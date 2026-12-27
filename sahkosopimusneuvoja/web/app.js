// Sähkösopimusneuvoja — käyttöliittymän logiikka.
// Vaihe 1: tiedoston luku ja ajanjakson oletukset. Laskenta tulee seuraavassa vaiheessa.

const $ = (id) => document.getElementById(id);
const TUNNIT = 3600 * 1000;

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

// Oletus: viimeisin täysi kuukausi tästä päivästä.
$("loppu").value = edellinenKuukausi(new Date());

$("tiedosto").addEventListener("change", async () => {
  const f = $("tiedosto").files[0];
  $("tiedostotieto").textContent = "";
  if (!f) return;
  const teksti = await f.text();
  const riveja = teksti.split(/\r?\n/).filter((r) => r.trim()).length - 1;
  const taysi = viimeisinTaysiKuukausi(teksti);
  $("tiedostotieto").textContent = f.name + " · " + riveja.toLocaleString("fi-FI") + " riviä" +
    (taysi ? " · viimeisin täysi kuukausi " + taysi : "");
  if (taysi) {
    $("loppu").value = taysi;
    if ($("alku").value && $("loppu").value < $("alku").value) $("alku").value = "2024-01";
  }
});

$("lomake").addEventListener("submit", (e) => {
  e.preventDefault();
  const f = $("tiedosto").files[0];
  if (!f) {
    naytaViesti("Valitse ensin kulutustiedosto (CSV). Voit ladata omasi osoitteesta oma.datahub.fi.", true);
    return;
  }
  const alku = $("alku").value || "2024-01";
  const loppu = $("loppu").value;
  if (loppu && loppu < alku) {
    naytaViesti("Ajanjakson loppu on ennen alkua. Tarkista päivämäärät.", true);
    return;
  }
  naytaViesti("Ajanjakso " + alku + " – " + (loppu || "viimeisin täysi kuukausi") +
    " valittu. Analyysi ei ole vielä käytössä — laskenta tulee seuraavassa vaiheessa.");
});
