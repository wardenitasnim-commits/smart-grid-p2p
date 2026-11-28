"""
Serveur local du tableau de bord : la page web affiche les données calculées par le code PYTHON du projet.

    python scripts/serve_dashboard.py            puis ouvrir http://localhost:8000
    python scripts/serve_dashboard.py --port 8080 --web3

Aucune installation : uniquement la bibliothèque standard + les modules du projet.
Chaque action dans le navigateur déclenche un appel Python visible dans ce terminal.
"""
import argparse
import os
import sys
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from smartgrid.ai_forecast import SolarForecaster  # noqa: E402
from smartgrid.ledger import make_ledger  # noqa: E402
from smartgrid.webapi import Session  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def main():
    ap = argparse.ArgumentParser(description="Serveur du dashboard Smart Grid P2P")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--web3", action="store_true", help="vrai smart contract Solidity (si web3 installé)")
    ap.add_argument("--chain", default="http://127.0.0.1:8545", help="adresse du réseau blockchain (Hardhat)")
    ap.add_argument("--no-chain", action="store_true", help="ne pas utiliser la blockchain (règles du contrat en Python)")
    a = ap.parse_args()

    print("Entraînement de l'IA...", end=" ", flush=True)
    t = time.time()
    forecaster = SolarForecaster()
    print(f"prêt en {time.time() - t:.1f} s ({forecaster.main_name})")

    def ledger_factory():
        if not a.no_chain:
            ledger, msg = make_ledger(chain_url=a.chain)
            if hasattr(ledger, "explorer"):
                return ledger, msg
            print(f"[serveur] {msg}")
        ledger, msg = make_ledger(prefer_web3=a.web3)
        if not a.web3:
            msg = "Règles du smart contract (PythonLedger)"
        return ledger, msg

    session = Session(forecaster, ledger_factory, verbose=True)

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kw):
            super().__init__(*args, directory=os.path.join(ROOT, "web"), **kw)

        def do_GET(self):
            u = urlparse(self.path)
            if u.path == "/":
                self.path = "/dashboard.html"
            if u.path.startswith("/api/"):
                if u.path == "/api/ping":
                    body = b'{"ok": true}'
                else:
                    body = session.handle(u.path, parse_qs(u.query))
                if body is None:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            super().do_GET()

        def log_message(self, *args):  # on n'affiche que les messages du serveur (plus lisible en démo)
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    print(f"\n☀️  Dashboard alimenté par Python : ouvrez http://localhost:{a.port}")
    print("   (Ctrl+C pour arrêter)\n")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nServeur arrêté.")


if __name__ == "__main__":
    main()
