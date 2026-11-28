"""
Smart Grid P2P : simulation des foyers, blockchain locale (chaînage de hash), contrôle par IA
et exécution des échanges par le registre (smart contract ou son équivalent Python).

Lancer seul : python -m smartgrid.simulation
"""
import hashlib
import json
import math
import random
import time
from dataclasses import dataclass, field


from .ledger import LedgerError
from .solar import Weather, pv_output_per_kwp


# ------------------------------------------------------------------
# Blockchain locale
# ------------------------------------------------------------------
class Blockchain:
    def __init__(self):
        self.chain = []
        self._add_block({"type": "genesis"}, previous_hash="0" * 64)

    @staticmethod
    def _hash(block: dict) -> str:
        payload = json.dumps(block, sort_keys=True).encode()
        return hashlib.sha256(payload).hexdigest()

    def _add_block(self, data: dict, previous_hash: str):
        block = {
            "index": len(self.chain),
            "timestamp": time.time(),
            "data": data,
            "previous_hash": previous_hash,
        }
        block["hash"] = self._hash({k: v for k, v in block.items() if k != "hash"})
        self.chain.append(block)
        return block

    def add_transaction(self, data: dict):
        return self._add_block(data, self.chain[-1]["hash"])

    def first_invalid(self) -> int:
        """Index du premier bloc incohérent, ou -1 si toute la chaîne est valide."""
        for i in range(1, len(self.chain)):
            cur, prev = self.chain[i], self.chain[i - 1]
            recomputed = self._hash({k: v for k, v in cur.items() if k != "hash"})
            if cur["hash"] != recomputed or cur["previous_hash"] != prev["hash"]:
                return i
        return -1

    def is_valid(self) -> bool:
        return self.first_invalid() == -1


# ------------------------------------------------------------------
# Foyers virtuels
# ------------------------------------------------------------------
@dataclass
class Household:
    name: str
    panel_kwp: float          # puissance crête des panneaux
    base_load_kw: float       # consommation de base
    has_ev: bool = False      # véhicule électrique
    tokens: float = 1000.0    # solde en jetons (1 jeton = 1 centime)
    energy_sold_kwh: float = 0.0
    energy_bought_kwh: float = 0.0
    history: list = field(default_factory=list)

    def production_kw(self, hour: float, cloud: float, temp: float) -> float:
        """Production réelle selon l'heure, les nuages et la température."""
        noise = random.uniform(0.97, 1.03)  # toujours tiré, pour garder des simulations comparables
        return self.panel_kwp * pv_output_per_kwp(hour, cloud, temp, noise)

    def consumption_kw(self, hour: float) -> float:
        """Pics matin et soir, recharge VE l'après-midi pour certains foyers."""
        peak = 0.6 * math.exp(-((hour - 8) / 1.5) ** 2) + 1.0 * math.exp(-((hour - 20) / 2) ** 2)
        load = self.base_load_kw * (0.6 + peak) * random.uniform(0.9, 1.1)
        if self.has_ev and 12 <= hour <= 16:
            load += 3.7  # recharge VE
        return load


PRICE_PER_KWH = 15  # jetons (centimes) par kWh échangé

# Le contrat ne gère que des entiers : il compte en MILLI-jetons (1 jeton = 1000 unités du contrat).
# Sans cela, un petit échange (ex. 20 Wh) coûterait 0 jeton à cause de l'arrondi à l'entier inférieur.
TOKEN_SCALE = 1000

# Fraude simulée : le compteur de ce foyer gonfle sa production entre 11h et 14h
DEFAULT_FRAUD = {"household": "Maison Delta", "factor": 2.0, "from": 11.0, "to": 14.0}


class SmartGrid:
    def __init__(self, households=None, seed=42, forecaster=None, fraud=None,
                 ledger=None, quota_wh=20000):
        """
        forecaster : SolarForecaster (IA) ou None. Si fourni, les mesures suspectes sont bloquées.
        fraud      : dict décrivant une fraude simulée (voir DEFAULT_FRAUD) ou None.
        ledger     : registre (Web3Ledger = vrai smart contract, ou PythonLedger) qui EXÉCUTE les échanges.
                     Si None, les échanges sont calculés directement en Python (mode simple).
        quota_wh   : quota de vente journalier de chaque foyer producteur, en Wh (mode ledger).
        """
        random.seed(seed)
        self.noise_rng = random.Random(seed + 7)  # bruit de la prévision météo (module standard : pas de numpy.random)
        self.weather = Weather(seed)
        self.weather.new_day()
        self.forecaster = forecaster
        self.fraud = fraud
        self.households = households or [
            Household("Maison Alpha", panel_kwp=6.0, base_load_kw=0.5),
            Household("Maison Beta", panel_kwp=4.0, base_load_kw=0.7, has_ev=True),
            Household("Appartement Gamma", panel_kwp=0.0, base_load_kw=0.6),
            Household("Maison Delta", panel_kwp=5.0, base_load_kw=0.8),
        ]
        self.chain = Blockchain()
        for h in self.households:
            self.chain.add_transaction(
                {"type": "register", "household": h.name, "tokens": h.tokens}
            )
        self.hour = 6.0
        self.step_hours = 0.5
        self.trades = []
        self.anomalies = []
        self.rejected = []            # échanges refusés par le contrat (quota, jetons...)
        self.ledger = ledger
        if self.ledger is not None:
            for h in self.households:
                self.ledger.register(h.name, int(h.tokens * TOKEN_SCALE), quota_wh if h.panel_kwp > 0 else 0)

    def _execute_on_ledger(self, buyer, seller, qty_kwh):
        """Demande au contrat d'exécuter l'échange. Retourne (kWh, jetons, tx) ou None si refusé."""
        wh = int(qty_kwh * 1000)
        wh = min(wh, self.ledger.remaining_quota(seller.name))               # quota du vendeur
        wh = min(wh, self.ledger.tokens(buyer.name) * 1000 // (PRICE_PER_KWH * TOKEN_SCALE))  # moyens de l'acheteur
        if wh <= 0:
            return None
        try:
            res = self.ledger.buy(buyer.name, seller.name, wh, PRICE_PER_KWH * TOKEN_SCALE)
        except LedgerError as e:
            self.rejected.append({"hour": self.hour, "seller": seller.name, "buyer": buyer.name,
                                  "energy_wh": wh, "reason": str(e)})
            return None
        buyer.tokens = self.ledger.tokens(buyer.name) / TOKEN_SCALE
        seller.tokens = self.ledger.tokens(seller.name) / TOKEN_SCALE
        kwh = wh / 1000
        buyer.energy_bought_kwh += kwh
        seller.energy_sold_kwh += kwh
        return kwh, res["total"] / TOKEN_SCALE, res["tx"]

    def step(self):
        """Avance d'un pas de temps : mesure, contrôle IA, puis appariement vendeurs/acheteurs."""
        dt = self.step_hours
        cloud, temp = self.weather.sample(self.hour)

        # Prévision IA (la météo "prévue" est la météo réelle + une erreur de prévision)
        expected_pk = forecast_pk = None
        if self.forecaster:
            expected_pk = self.forecaster.predict(self.hour, cloud, temp)
            cloud_fc = float(min(1.0, max(0.0, cloud + self.noise_rng.gauss(0, 0.1))))
            forecast_pk = self.forecaster.predict(self.hour, cloud_fc, temp)

        snapshot = []
        sellers, buyers = [], []
        for h in self.households:
            true_prod = h.production_kw(self.hour, cloud, temp)
            reported = true_prod
            if (self.fraud and h.name == self.fraud["household"]
                    and self.fraud["from"] <= self.hour <= self.fraud["to"]):
                reported = true_prod * self.fraud["factor"]  # compteur truqué

            flagged = False
            validated = reported
            if (self.forecaster and h.panel_kwp > 0
                    and reported / h.panel_kwp - expected_pk > self.forecaster.threshold):
                flagged = True
                validated = expected_pk * h.panel_kwp  # on ne crédite que la production plausible
                event = {
                    "type": "anomaly", "hour": self.hour, "household": h.name,
                    "reported_kw": round(reported, 3), "expected_kw": round(validated, 3),
                }
                if self.ledger is not None and hasattr(self.ledger, "report_fraud"):
                    # l'alerte est inscrite dans la VRAIE blockchain (transaction reportFraud)
                    event["tx"] = self.ledger.report_fraud(h.name, int(reported * 1000), int(validated * 1000))
                self.chain.add_transaction(dict(event))
                self.anomalies.append(event)

            cons = h.consumption_kw(self.hour)
            net_kwh = (validated - cons) * dt
            snapshot.append({
                "hour": self.hour, "household": h.name,
                "production_kw": reported,           # ce que dit le compteur
                "true_production_kw": true_prod,     # la réalité (inconnue du réseau)
                "validated_kw": validated,           # ce qui est pris en compte après contrôle IA
                "expected_kw": None if expected_pk is None else expected_pk * h.panel_kwp,
                "forecast_kw": None if forecast_pk is None else forecast_pk * h.panel_kwp,
                "consumption_kw": cons, "net_kwh": net_kwh,
                "cloud": cloud, "temp": temp, "flagged": flagged,
            })
            if net_kwh > 0:
                sellers.append([h, net_kwh])
            elif net_kwh < 0:
                buyers.append([h, -net_kwh])

        # Mode smart contract : chaque vendeur DÉCLARE son surplus (en Wh entiers) au contrat
        if self.ledger is not None:
            for s in sellers:
                wh = int(s[1] * 1000)
                s[1] = wh / 1000
                if wh > 0:
                    self.ledger.declare_surplus(s[0].name, wh)

        # Automatisation du "smart contract" : on apparie surplus et besoins
        # Règle d'appariement : le besoin de chaque acheteur est réparti AU PRORATA des surplus
        for buyer, need in buyers:
            total_avail = sum(s[1] for s in sellers)
            if total_avail <= 1e-9:
                break
            served = min(need, total_avail)
            for s in sellers:
                seller, available = s
                if available <= 1e-9:
                    continue
                qty = served * available / total_avail
                tx = None
                if self.ledger is not None:
                    done = self._execute_on_ledger(buyer, seller, qty)   # le CONTRAT exécute l'échange
                    if done is None:
                        continue
                    qty, price, tx = done
                else:
                    price = round(qty * PRICE_PER_KWH, 2)
                    if buyer.tokens < price:
                        qty = buyer.tokens / PRICE_PER_KWH
                        price = round(qty * PRICE_PER_KWH, 2)
                    if qty <= 1e-6:
                        continue
                    buyer.tokens -= price
                    seller.tokens += price
                    buyer.energy_bought_kwh += qty
                    seller.energy_sold_kwh += qty
                s[1] -= qty
                trade = {
                    "type": "trade",
                    "hour": self.hour,
                    "seller": seller.name,
                    "buyer": buyer.name,
                    "energy_kwh": round(qty, 4),
                    "price_tokens": price,
                }
                if tx:
                    trade["tx"] = tx
                block = self.chain.add_transaction(dict(trade))  # copie : le bloc ne doit plus changer
                trade["block_hash"] = block["hash"]
                trade["block_index"] = block["index"]
                self.trades.append(trade)

        self.hour += dt
        if self.hour > 20:
            self.hour = 6.0
            self.weather.new_day()
            if self.ledger is not None:
                self.ledger.reset_day()      # nouveaux quotas pour la journée suivante
        return snapshot

    def run_day(self):
        data = []
        steps = int((20 - 6) / self.step_hours) + 1
        for _ in range(steps):
            data.extend(self.step())
        return data


if __name__ == "__main__":
    grid = SmartGrid()
    grid.run_day()
    print(f"Transactions : {len(grid.trades)}")
    print(f"Blocs : {len(grid.chain.chain)}  | Chaîne valide : {grid.chain.is_valid()}")
    for h in grid.households:
        print(f"{h.name:20s} vendu {h.energy_sold_kwh:6.2f} kWh | acheté {h.energy_bought_kwh:6.2f} kWh | solde {h.tokens:8.2f} jetons")
