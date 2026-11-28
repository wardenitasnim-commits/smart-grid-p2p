"""
API web minimale (bibliothèque standard uniquement : aucune installation, rien à faire bloquer par Windows).

Le serveur fait tourner la VRAIE simulation Python (SmartGrid, PythonLedger/Web3Ledger, Blockchain, IA)
et la publie en JSON. La page web/dashboard.html ne fait alors qu'AFFICHER ces données : elle ne calcule rien.

    Navigateur  --(HTTP GET /api/step)-->  serve_dashboard.py  -->  SmartGrid.step()  -->  JSON  -->  affichage
"""
import json
import threading

from .simulation import DEFAULT_FRAUD, SmartGrid, TOKEN_SCALE


class Session:
    """Une simulation en cours, pilotée pas à pas depuis le navigateur."""

    def __init__(self, forecaster, make_ledger_fn, verbose=False):
        self.verbose = verbose            # True : affiche chaque appel dans le terminal du serveur
        self.forecaster = forecaster
        self.make_ledger_fn = make_ledger_fn
        self.lock = threading.Lock()
        self.reset(ai=True, fraud=False, quota_kwh=8.0)

    def _log(self, message):
        if self.verbose:
            print(message)

    # ---------- commandes ----------
    def reset(self, ai, fraud, quota_kwh):
        self.ai, self.fraud, self.quota_kwh = ai, fraud, quota_kwh
        ledger, self.ledger_msg = self.make_ledger_fn()
        self.grid = SmartGrid(seed=42, forecaster=self.forecaster if ai else None,
                              fraud=DEFAULT_FRAUD if fraud else None,
                              ledger=ledger, quota_wh=int(quota_kwh * 1000))
        self.readings, self.done = [], False
        self._log(f"[serveur] nouvelle simulation : IA={ai} fraude={fraud} quota={quota_kwh} kWh | {self.ledger_msg}")

    def step(self):
        if self.done:                       # nouvelle journée : on repart de 6h
            self.readings, self.done = [], False
        snap = self.grid.step()
        h = snap[0]["hour"]
        self.readings.append({"hour": h, "hh": [
            {"name": s["household"], "prod": s["production_kw"], "cons": s["consumption_kw"],
             "expected": s["expected_kw"], "flagged": s["flagged"]} for s in snap]})
        if h >= 20:
            self.done = True
        self._log(f"[serveur] SmartGrid.step() à {int(h):02d}h{int(round((h % 1) * 60)):02d} : "
              f"{len(self.grid.trades)} échanges, {len(self.grid.anomalies)} alertes IA, {len(self.grid.chain.chain)} blocs")

    def day(self):
        if self.done:
            self.readings, self.done = [], False
        while not self.done:
            self.step()

    def tamper(self):
        for b in self.grid.chain.chain:
            if b["data"].get("type") == "trade":
                b["data"]["energy_kwh"] = 999
                self._log(f"[serveur] falsification du bloc #{b['index']} (sans recalcul des hash)")
                return

    # ---------- état publié ----------
    def state(self):
        g, L, fc = self.grid, self.grid.ledger, self.forecaster
        bad = g.chain.first_invalid()
        return {
            "source": "python", "ledger": self.ledger_msg, "chainMode": hasattr(L, "explorer"), "hour": g.hour, "done": self.done,
            "households": [{
                "name": h.name, "kwp": h.panel_kwp, "ev": h.has_ev,
                "sold": h.energy_sold_kwh, "bought": h.energy_bought_kwh,
                "tokens_milli": L.tokens(h.name) if L else int(h.tokens * TOKEN_SCALE),
                "quota_left_wh": L.remaining_quota(h.name) if L else 0,
            } for h in g.households],
            "readings": self.readings,
            "trades": [{"id": i, "hour": t["hour"], "seller": t["seller"], "buyer": t["buyer"],
                        "energy_wh": round(t["energy_kwh"] * 1000), "total": round(t["price_tokens"] * TOKEN_SCALE),
                        "block": t["block_index"], "tx": t.get("tx")} for i, t in enumerate(g.trades)],
            "anomalies": g.anomalies, "rejected": g.rejected,
            "blocks": g.chain.chain, "valid": bad == -1, "bad": bad,
            "forecaster": {
                "name": fc.main_name, "nTrain": fc.n_train, "nTest": fc.n_test,
                "r2": fc.metrics[fc.main_name]["R2"], "mae": fc.metrics[fc.main_name]["MAE"],
                "threshold": fc.threshold, "falsePositive": fc.false_positive_rate,
            },
        }

    def handle(self, path, query):
        with self.lock:
            if path == "/api/reset":
                self.reset(query.get("ai", ["1"])[0] == "1", query.get("fraud", ["0"])[0] == "1",
                           float(query.get("quota", ["8"])[0]))
            elif path == "/api/step":
                self.step()
            elif path == "/api/day":
                self.day()
            elif path == "/api/tamper":
                self.tamper()
            elif path == "/api/chain":
                return json.dumps(self.chain_state()).encode()
            elif path == "/api/chain/lookup":
                L = self.grid.ledger
                res = L.lookup(query.get("q", [""])[0]) if hasattr(L, "lookup") else {"type": "erreur", "data": "Pas de blockchain connectée"}
                return json.dumps(res).encode()
            elif path == "/api/calldata":
                return json.dumps(self.calldata(query)).encode()
            elif path != "/api/state":
                return None
            return json.dumps(self.state()).encode()

    # ---------- blockchain (explorateur et MetaMask) ----------
    def chain_state(self):
        L = self.grid.ledger
        if not hasattr(L, "explorer"):
            return {"enabled": False, "message": "Aucune blockchain connectée : lancez « npx hardhat node » puis relancez le serveur."}
        try:
            return L.explorer()
        except Exception as e:                      # réseau arrêté en cours de route...
            return {"enabled": False, "message": f"Blockchain injoignable : {e}"}

    def calldata(self, query):
        L = self.grid.ledger
        if not hasattr(L, "calldata"):
            return {"error": "Pas de blockchain connectée"}
        try:
            return L.calldata(query.get("fn", [""])[0], seller=query.get("seller", [""])[0],
                              wh=query.get("wh", ["0"])[0], price=query.get("price", ["15000"])[0])
        except Exception as e:
            return {"error": str(e)}
