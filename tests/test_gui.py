import http.client
import json
import threading
from http.server import ThreadingHTTPServer

import pytest

from sahkosopimusneuvoja import gui
from sahkosopimusneuvoja.sources import futures, spot


@pytest.fixture
def palvelin(tasahinnat, keinokayra, monkeypatch):
    """Käynnistä paikallinen palvelin satunnaiseen porttiin; ei verkkoa."""
    monkeypatch.setattr(spot, "ensure", lambda *a, **k: (tasahinnat, None))
    monkeypatch.setattr(futures, "ensure_curve", lambda today=None: (keinokayra, None))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), gui.Kasittelija)
    threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    yield srv.server_address[1]
    srv.shutdown()
    srv.server_close()


def pyynto(portti, metodi, polku, runko=None):
    yhteys = http.client.HTTPConnection("127.0.0.1", portti, timeout=10)
    try:
        otsikot = {"Content-Type": "application/json"} if runko is not None else {}
        yhteys.request(metodi, polku, body=runko, headers=otsikot)
        vastaus = yhteys.getresponse()
        return vastaus.status, vastaus.getheader("Content-Type"), vastaus.read()
    finally:
        yhteys.close()


def test_static_files_are_served(palvelin):
    koodi, tyyppi, data = pyynto(palvelin, "GET", "/")
    assert koodi == 200 and "text/html" in tyyppi
    assert "Sähkösopimusneuvoja".encode() in data

    koodi, tyyppi, data = pyynto(palvelin, "GET", "/app.js")
    assert koodi == 200 and "javascript" in tyyppi
    assert b"/analyysi" in data

    koodi, tyyppi, data = pyynto(palvelin, "GET", "/METHODS.txt")
    assert koodi == 200 and "text/plain" in tyyppi
    assert b"LASKENTAMENETELM" in data


def test_missing_file_and_traversal_return_404(palvelin):
    assert pyynto(palvelin, "GET", "/puuttuu.html")[0] == 404
    assert pyynto(palvelin, "GET", "/../pyproject.toml")[0] == 404


def test_analyysi_returns_report_json(palvelin, kahden_kuukauden_csv):
    runko = json.dumps({"csv": kahden_kuukauden_csv, "alku": "2025-01", "loppu": "2025-02"})
    koodi, tyyppi, data = pyynto(palvelin, "POST", "/analyysi", runko.encode("utf-8"))
    assert koodi == 200 and "application/json" in tyyppi
    tulos = json.loads(data)
    assert tulos["period"]["months"] == 2
    assert tulos["offers"]
    assert tulos["profile"]["shares"][0]["month"] == 1


def test_analyysi_with_broken_csv_is_400_with_finnish_message(palvelin):
    runko = json.dumps({"csv": "ei;csv;tiedosto", "alku": "2025-01", "loppu": "2025-02"})
    koodi, _tyyppi, data = pyynto(palvelin, "POST", "/analyysi", runko.encode("utf-8"))
    assert koodi == 400
    assert "virhe" in json.loads(data)


def test_unknown_post_path_is_404_and_empty_body_is_413(palvelin):
    assert pyynto(palvelin, "POST", "/muu", b"{}")[0] == 404
    assert pyynto(palvelin, "POST", "/analyysi", b"")[0] == 413
