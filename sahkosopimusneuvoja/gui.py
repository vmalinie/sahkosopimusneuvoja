#!/usr/bin/env python3
"""
Sähkösopimusneuvoja — paikallinen käyttöliittymä.

    python3 -m sahkosopimusneuvoja.gui          # avaa http://127.0.0.1:8765
    python3 -m sahkosopimusneuvoja.gui --port 9000 --no-browser

Vain standardikirjasto. Palvelin kuuntelee vain osoitteessa 127.0.0.1 eikä pidä tilaa;
selain lähettää kulutustiedoston tälle paikalliselle palvelimelle eikä mihinkään muualle.
"""

import argparse
import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import report

WEB = Path(__file__).resolve().parent / "web"
MAX_PYYNTO = 40 * 1024 * 1024

TYYPIT = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".txt": "text/plain; charset=utf-8",
}


class Kasittelija(BaseHTTPRequestHandler):
    server_version = "Sahkosopimusneuvoja/0.1"

    def log_message(self, fmt, *args):
        pass

    def _laheta(self, koodi, data, tyyppi):
        self.send_response(koodi)
        self.send_header("Content-Type", tyyppi)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        polku = self.path.split("?", 1)[0]
        nimi = "index.html" if polku == "/" else polku.lstrip("/")
        tiedosto = (WEB / nimi).resolve()
        if WEB not in tiedosto.parents and tiedosto != WEB / "index.html":
            self._laheta(404, b"not found", "text/plain; charset=utf-8")
            return
        if not tiedosto.is_file():
            self._laheta(404, b"not found", "text/plain; charset=utf-8")
            return
        tyyppi = TYYPIT.get(tiedosto.suffix, "application/octet-stream")
        self._laheta(200, tiedosto.read_bytes(), tyyppi)

    def _laheta_json(self, koodi, data):
        self._laheta(koodi, json.dumps(data, ensure_ascii=False).encode("utf-8"),
                     "application/json; charset=utf-8")

    def do_POST(self):
        if self.path.split("?", 1)[0] != "/analyysi":
            self._laheta(404, b"not found", "text/plain; charset=utf-8")
            return
        try:
            pituus = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            pituus = 0
        if pituus <= 0 or pituus > MAX_PYYNTO:
            self._laheta_json(413, {"virhe": "pyyntö on tyhjä tai liian suuri"})
            return
        try:
            pyynto = json.loads(self.rfile.read(pituus).decode("utf-8"))
            tulos = report.run(
                pyynto.get("csv") or "",
                pyynto.get("alku") or None,
                pyynto.get("loppu") or None,
            )
        except (ValueError, RuntimeError, KeyError, TypeError) as virhe:
            self._laheta_json(400, {"virhe": str(virhe)})
            return
        self._laheta_json(200, tulos)


def main():
    ap = argparse.ArgumentParser(description="Sähkösopimusneuvojan paikallinen käyttöliittymä")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()

    if not WEB.is_dir():
        raise SystemExit(f"web-kansiota ei löydy: {WEB}")

    srv = ThreadingHTTPServer((a.host, a.port), Kasittelija)
    url = f"http://{a.host}:{a.port}/"
    print(f"Sähkösopimusneuvoja → {url}   (Ctrl-C lopettaa)", flush=True)
    if not a.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nlopetettu")
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
