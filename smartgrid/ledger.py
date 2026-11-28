"""
Registre d'échanges : l'endroit où les échanges d'énergie sont EXÉCUTÉS et enregistrés.

Deux implémentations avec la même interface :

- Web3Ledger   : compile et déploie le VRAI contrat EnergyP2P.sol sur une blockchain locale simulée
                 (web3.py + eth-tester) puis appelle ses fonctions. C'est le mode « smart contract ».
                 Nécessite : pip install web3 "eth-tester[py-evm]" py-solc-x (+ internet la 1re fois
                 pour télécharger le compilateur Solidity).
- PythonLedger : reproduit EXACTEMENT les mêmes règles que le contrat (surplus, quota, jetons) en Python.
                 Sert de solution de repli et de modèle de test, sans aucune installation.

Unités (comme dans le contrat) : énergie en Wh (entiers), jetons entiers, prix en jetons par kWh.
"""
import os


DEFAULT_SOL_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "contracts", "EnergyP2P.sol")


class LedgerError(Exception):
    """Échange refusé (équivalent d'un « revert » du smart contract)."""


# ----------------------------------------------------------------------------
class PythonLedger:
    kind = "Règles du contrat reproduites en Python"

    def __init__(self):
        self.h = {}          # nom -> dict(energy, tokens, quota, sold)
        self.trades = []
        self.alerts = []

    def register(self, name, tokens, quota_wh):
        if name in self.h:
            raise LedgerError("Deja enregistre")
        self.h[name] = {"energy": 0, "tokens": int(tokens), "quota": int(quota_wh), "sold": 0}

    def declare_surplus(self, name, wh):
        if wh <= 0:
            raise LedgerError("Surplus nul")
        self.h[name]["energy"] += int(wh)

    def remaining_quota(self, name):
        s = self.h[name]
        return max(0, s["quota"] - s["sold"])

    def tokens(self, name):
        return self.h[name]["tokens"]

    def energy_balance(self, name):
        return self.h[name]["energy"]

    def reset_day(self):
        for s in self.h.values():
            s["sold"] = 0

    def buy(self, buyer, seller, wh, price_per_kwh):
        wh, price_per_kwh = int(wh), int(price_per_kwh)
        if seller == buyer:
            raise LedgerError("Auto-achat interdit")
        if wh <= 0:
            raise LedgerError("Quantite nulle")
        s, b = self.h[seller], self.h[buyer]
        if s["energy"] < wh:
            raise LedgerError("Surplus insuffisant")
        if s["sold"] + wh > s["quota"]:
            raise LedgerError("Quota journalier depasse")
        total = wh * price_per_kwh // 1000
        if b["tokens"] < total:
            raise LedgerError("Jetons insuffisants")
        s["energy"] -= wh
        s["sold"] += wh
        s["tokens"] += total
        b["tokens"] -= total
        trade = {"id": len(self.trades), "seller": seller, "buyer": buyer, "energy_wh": wh,
                 "price_per_kwh": price_per_kwh, "total": total, "tx": f"py-{len(self.trades)}"}
        self.trades.append(trade)
        return trade

    def report_fraud(self, name, declared_w, expected_w):
        self.alerts.append({"id": len(self.alerts), "account": name, "declared_w": int(declared_w),
                            "expected_w": int(expected_w)})
        return f"py-alert-{len(self.alerts) - 1}"

    def get_trades(self):
        return list(self.trades)


# ----------------------------------------------------------------------------
class Web3Ledger:
    kind = "Vrai smart contract Solidity (web3 + blockchain locale eth-tester)"

    def __init__(self, sol_path=None, solc_version="0.8.20"):
        sol_path = sol_path or DEFAULT_SOL_PATH
        from web3 import EthereumTesterProvider, Web3
        import solcx

        if solc_version not in [str(v) for v in solcx.get_installed_solc_versions()]:
            solcx.install_solc(solc_version)          # nécessite internet la 1re fois
        # evm_version "paris" : évite l'opcode PUSH0 que l'EVM de eth-tester ne gère pas toujours
        compiled = solcx.compile_files([sol_path], output_values=["abi", "bin"],
                                       solc_version=solc_version, evm_version="paris")
        key = next(k for k in compiled if k.endswith(":EnergyP2P"))
        iface = compiled[key]

        self.w3 = Web3(EthereumTesterProvider())
        self.owner = self.w3.eth.accounts[0]
        factory = self.w3.eth.contract(abi=iface["abi"], bytecode="0x" + iface["bin"])
        tx = factory.constructor().transact({"from": self.owner})
        receipt = self.w3.eth.wait_for_transaction_receipt(tx)
        self.c = self.w3.eth.contract(address=receipt.contractAddress, abi=iface["abi"])
        self.addr = {}                                  # nom -> adresse du compte
        self._accounts = list(self.w3.eth.accounts[1:])

    # -- utilitaires --
    def _send(self, fn, sender):
        try:
            tx = fn.transact({"from": sender})
            return self.w3.eth.wait_for_transaction_receipt(tx)
        except Exception as e:                          # revert du contrat
            raise LedgerError(str(e)) from e

    # -- interface commune --
    def register(self, name, tokens, quota_wh):
        if not self._accounts:
            raise LedgerError("Plus de comptes disponibles (9 foyers maximum)")
        self.addr[name] = self._accounts.pop(0)
        self._send(self.c.functions.registerHousehold(self.addr[name], name, int(tokens), int(quota_wh)), self.owner)

    def declare_surplus(self, name, wh):
        self._send(self.c.functions.declareSurplus(int(wh)), self.addr[name])

    def remaining_quota(self, name):
        return int(self.c.functions.remainingQuotaWh(self.addr[name]).call())

    def tokens(self, name):
        return int(self.c.functions.households(self.addr[name]).call()[3])

    def energy_balance(self, name):
        return int(self.c.functions.households(self.addr[name]).call()[2])

    def reset_day(self):
        self._send(self.c.functions.resetDay(), self.owner)

    def buy(self, buyer, seller, wh, price_per_kwh):
        receipt = self._send(
            self.c.functions.buyEnergy(self.addr[seller], int(wh), int(price_per_kwh)), self.addr[buyer])
        i = int(self.c.functions.getTradeCount().call()) - 1
        t = self.c.functions.trades(i).call()
        return {"id": t[0], "seller": seller, "buyer": buyer, "energy_wh": t[3],
                "price_per_kwh": t[4], "total": t[5], "tx": receipt.transactionHash.hex()}

    def get_trades(self):
        names = {a: n for n, a in self.addr.items()}
        out = []
        for i in range(int(self.c.functions.getTradeCount().call())):
            t = self.c.functions.trades(i).call()
            out.append({"id": t[0], "seller": names.get(t[1], t[1]), "buyer": names.get(t[2], t[2]),
                        "energy_wh": t[3], "price_per_kwh": t[4], "total": t[5]})
        return out


# ----------------------------------------------------------------------------
def make_ledger(prefer_web3=True, sol_path=None, chain_url=None):
    """Retourne (ledger, message).

    - chain_url : adresse du réseau blockchain (Hardhat). Si le réseau répond, le contrat y est déployé
                  et chaque échange devient une vraie transaction (ChainLedger).
    - sinon : essaie web3/eth-tester (si prefer_web3), puis bascule sur PythonLedger.
    """
    if chain_url:
        try:
            from .chain import ChainLedger
            led = ChainLedger(chain_url)
            return led, f"Smart contract déployé sur la blockchain Hardhat ({chain_url}, chainId {led.chain_id})"
        except Exception as e:  # réseau absent, contrat non compilé...
            return PythonLedger(), f"Blockchain indisponible ({e}) : règles du contrat reproduites en Python."
    if prefer_web3:
        try:
            path = sol_path or DEFAULT_SOL_PATH
            led = Web3Ledger(path)
            return led, "Vrai smart contract Solidity exécuté sur blockchain locale (web3)."
        except Exception as e:
            return PythonLedger(), f"web3/solc indisponible ({type(e).__name__}) : règles du contrat reproduites en Python."
    return PythonLedger(), "Règles du contrat reproduites en Python."
