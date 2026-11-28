"""
Liaison Python <-> vraie blockchain (réseau local Hardhat, JSON-RPC).

Ce module remplace web3.py par ~300 lignes de bibliothèque standard : aucune installation Python
supplémentaire (donc rien à faire bloquer par Windows). Il contient :

- keccak256        : la fonction de hachage d'Ethereum (≠ SHA-3 standard), pour calculer les sélecteurs de fonctions ;
- encode_call      : encodage ABI des appels au smart contract (adresses, entiers, chaînes) ;
- Rpc              : client JSON-RPC (eth_sendTransaction, eth_call, eth_getBlockByNumber...) ;
- ChainLedger      : même interface que PythonLedger, mais chaque opération est une VRAIE transaction
                     envoyée au contrat EnergyP2P déployé sur le réseau, donc minée dans un bloc ;
- ChainLedger.explorer() : données de l'explorateur de blocs affiché dans le dashboard.

Le réseau est lancé avec :  npx hardhat node      (20 comptes de test déverrouillés, 10 000 ETH chacun).
Le contrat est compilé avec : npx hardhat compile  (ABI + bytecode dans blockchain/artifacts/).
"""
import glob
import json
import os
import re
import time
import urllib.error
import urllib.request

from .ledger import LedgerError

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_RPC = "http://127.0.0.1:8545"


_SYNC_CACHE = {}


class ChainUnavailable(Exception):
    """Le réseau blockchain n'est pas joignable, ou le contrat n'est pas compilé."""


# ============================================================================
# keccak256 (Keccak-1600, rate 1088, padding 0x01 : celui d'Ethereum)
# ============================================================================
_RC = [
    0x0000000000000001, 0x0000000000008082, 0x800000000000808A, 0x8000000080008000,
    0x000000000000808B, 0x0000000080000001, 0x8000000080008081, 0x8000000000008009,
    0x000000000000008A, 0x0000000000000088, 0x0000000080008009, 0x000000008000000A,
    0x000000008000808B, 0x800000000000008B, 0x8000000000008089, 0x8000000000008003,
    0x8000000000008002, 0x8000000000000080, 0x000000000000800A, 0x800000008000000A,
    0x8000000080008081, 0x8000000000008080, 0x0000000080000001, 0x8000000080008008,
]
_ROT = [[0, 36, 3, 41, 18], [1, 44, 10, 45, 2], [62, 6, 43, 15, 61], [28, 55, 25, 21, 56], [27, 20, 39, 8, 14]]
_M64 = (1 << 64) - 1


def _rol(v, n):
    n %= 64
    return ((v << n) | (v >> (64 - n))) & _M64 if n else v


def _keccak_f(a):
    for rc in _RC:
        c = [a[x] ^ a[x + 5] ^ a[x + 10] ^ a[x + 15] ^ a[x + 20] for x in range(5)]
        d = [c[(x - 1) % 5] ^ _rol(c[(x + 1) % 5], 1) for x in range(5)]
        for i in range(25):
            a[i] ^= d[i % 5]
        b = [0] * 25
        for x in range(5):
            for y in range(5):
                b[y + 5 * ((2 * x + 3 * y) % 5)] = _rol(a[x + 5 * y], _ROT[x][y])
        for x in range(5):
            for y in range(5):
                a[x + 5 * y] = b[x + 5 * y] ^ ((~b[(x + 1) % 5 + 5 * y]) & b[(x + 2) % 5 + 5 * y])
        a[0] ^= rc


def keccak256(data: bytes, _pad: int = 0x01) -> bytes:
    rate = 136
    msg = bytearray(data)
    msg.append(_pad)   # 0x01 : Keccak d'Ethereum (0x06 donnerait le SHA3-256 standard, utilisé dans les tests)
    while len(msg) % rate:
        msg.append(0)
    msg[-1] |= 0x80
    a = [0] * 25
    for off in range(0, len(msg), rate):
        for i in range(rate // 8):
            a[i] ^= int.from_bytes(msg[off + 8 * i: off + 8 * i + 8], "little")
        _keccak_f(a)
    return b"".join(a[i].to_bytes(8, "little") for i in range(4))


# ============================================================================
# Encodage / décodage ABI (types utilisés par EnergyP2P : address, uint256, string)
# ============================================================================
def _word(n: int) -> bytes:
    return int(n).to_bytes(32, "big")


def _addr_word(a: str) -> bytes:
    return bytes(12) + bytes.fromhex(a[2:] if a.startswith("0x") else a)


def encode_args(types, args) -> bytes:
    head, tail = b"", b""
    base = 32 * len(types)
    for t, a in zip(types, args):
        if t == "address":
            head += _addr_word(a)
        elif t.startswith("uint"):
            head += _word(int(a))
        elif t == "bool":
            head += _word(1 if a else 0)
        elif t == "string":
            raw = a.encode("utf-8")
            head += _word(base + len(tail))
            tail += _word(len(raw)) + raw + bytes((-len(raw)) % 32)
        else:
            raise ValueError(f"type ABI non géré : {t}")
    return head + tail


def selector(signature: str) -> bytes:
    return keccak256(signature.encode())[:4]


def encode_call(signature: str, args) -> str:
    types = [t for t in signature[signature.index("(") + 1:-1].split(",") if t]
    return "0x" + (selector(signature) + encode_args(types, args)).hex()


def decode_words(hexdata: str):
    raw = bytes.fromhex(hexdata[2:] if hexdata.startswith("0x") else hexdata)
    return [int.from_bytes(raw[i:i + 32], "big") for i in range(0, len(raw) - len(raw) % 32, 32)]


def word_to_address(w: int) -> str:
    return "0x" + w.to_bytes(32, "big")[12:].hex()


def checksum(addr: str) -> str:
    """Adresse au format EIP-55 (majuscules/minuscules), comme dans MetaMask et Remix."""
    a = addr.lower().replace("0x", "")
    h = keccak256(a.encode()).hex()
    return "0x" + "".join(c.upper() if int(h[i], 16) >= 8 else c for i, c in enumerate(a))


# ============================================================================
# Client JSON-RPC
# ============================================================================
class Rpc:
    def __init__(self, url=DEFAULT_RPC, timeout=15):
        self.url, self.timeout, self._id = url, timeout, 0

    def call(self, method, params=None):
        self._id += 1
        body = json.dumps({"jsonrpc": "2.0", "id": self._id, "method": method, "params": params or []}).encode()
        req = urllib.request.Request(self.url, body, {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                out = json.loads(r.read())
        except (urllib.error.URLError, ConnectionError, TimeoutError, OSError) as e:
            raise ChainUnavailable(f"Réseau blockchain injoignable sur {self.url} ({e}). "
                                   f"Lancez « npx hardhat node » dans un autre terminal.") from e
        if "error" in out:
            raise LedgerError(_revert_reason(out["error"]))
        return out["result"]


def _revert_reason(err) -> str:
    msg = err.get("message", "") if isinstance(err, dict) else str(err)
    m = re.search(r"reason string '([^']*)'", msg)
    if m:
        return m.group(1)
    m = re.search(r"reverted with custom error '([^']*)'", msg)
    return m.group(1) if m else msg


def find_artifact():
    pattern = os.path.join(ROOT, "blockchain", "artifacts", "**", "EnergyP2P.json")
    files = [f for f in glob.glob(pattern, recursive=True) if "build-info" not in f and not f.endswith(".dbg.json")]
    if not files:
        raise ChainUnavailable("Contrat non compilé : lancez « npx hardhat compile » à la racine du projet.")
    return files[0]


# ============================================================================
# Registre branché sur la vraie blockchain
# ============================================================================
class ChainLedger:
    kind = "Smart contract Solidity déployé sur la blockchain locale Hardhat"

    def __init__(self, url=DEFAULT_RPC, artifact=None):
        self.rpc = Rpc(url)
        with open(artifact or find_artifact(), encoding="utf-8") as f:
            art = json.load(f)
        self.abi, self.bytecode = art["abi"], art["bytecode"]
        self.sigs = {}                                   # nom de fonction -> signature
        self.by_selector = {}                            # sélecteur -> nom (pour l'explorateur)
        for it in self.abi:
            if it["type"] == "function":
                sig = f"{it['name']}({','.join(i['type'] for i in it['inputs'])})"
                self.sigs[it["name"]] = sig
                self.by_selector["0x" + selector(sig).hex()] = it["name"]

        accounts = self.rpc.call("eth_accounts")
        if len(accounts) < 2:
            raise ChainUnavailable("Le nœud ne fournit pas de comptes déverrouillés (utilisez Hardhat).")
        self.accounts = [checksum(a) for a in accounts]
        self.owner = self.accounts[0]
        self.addr = {}                                   # nom du foyer -> adresse
        self._free = list(self.accounts[1:])
        self.chain_id = int(self.rpc.call("eth_chainId"), 16)
        self.client = self.rpc.call("web3_clientVersion")
        # cache des blocs lus, partagé entre les simulations successives (les blocs passés ne changent jamais) :
        # évite de relire toute la chaîne à chaque « Réinitialiser »
        self._cache = _SYNC_CACHE.setdefault(self.rpc.url, {"blocks": [], "next": None, "prev": None, "broken": None})
        self._reset_cache_if_node_restarted()
        self._deploy()

    # ---------- bas niveau ----------
    def _send(self, to, data, sender, gas=3_000_000):
        tx = {"from": sender, "data": data, "gas": hex(gas)}
        if to:
            tx["to"] = to
        h = self.rpc.call("eth_sendTransaction", [tx])
        for _ in range(100):
            rc = self.rpc.call("eth_getTransactionReceipt", [h])
            if rc:
                if rc.get("status") == "0x0":
                    raise LedgerError("Transaction annulée par le contrat")
                return h, rc
            time.sleep(0.05)
        raise LedgerError("Transaction non minée")

    def _transact(self, fn, args, sender):
        return self._send(self.contract, encode_call(self.sigs[fn], args), sender)

    def _view(self, fn, args):
        return decode_words(self.rpc.call("eth_call", [{"to": self.contract, "data": encode_call(self.sigs[fn], args)}, "latest"]))

    def _deploy(self):
        h, rc = self._send(None, self.bytecode, self.owner, gas=6_000_000)
        self.contract = checksum(rc["contractAddress"])
        self.deploy_tx = h

    # ---------- interface commune avec PythonLedger ----------
    def register(self, name, tokens, quota_wh):
        if not self._free:
            raise LedgerError("Plus de comptes disponibles (19 foyers maximum)")
        self.addr[name] = self._free.pop(0)
        self._transact("registerHousehold", [self.addr[name], name, int(tokens), int(quota_wh)], self.owner)

    def declare_surplus(self, name, wh):
        self._transact("declareSurplus", [int(wh)], self.addr[name])

    def remaining_quota(self, name):
        return self._view("remainingQuotaWh", [self.addr[name]])[0]

    def tokens(self, name):
        return self._view("tokenBalanceOf", [self.addr[name]])[0]

    def energy_balance(self, name):
        return self._view("energyBalanceOf", [self.addr[name]])[0]

    def reset_day(self):
        self._transact("resetDay", [], self.owner)

    def report_fraud(self, name, declared_w, expected_w):
        """Inscrit l'alerte de fraude dans la blockchain. Retourne le hash de la transaction."""
        return self._transact("reportFraud", [self.addr[name], int(declared_w), int(expected_w)], self.owner)[0]

    def buy(self, buyer, seller, wh, price_per_kwh):
        try:
            h, _ = self._transact("buyEnergy", [self.addr[seller], int(wh), int(price_per_kwh)], self.addr[buyer])
        except LedgerError as e:
            raise LedgerError(str(e)) from e
        i = self._view("getTradeCount", [])[0] - 1
        t = self._read_trade(i)
        return {"id": t["id"], "seller": seller, "buyer": buyer, "energy_wh": t["energy_wh"],
                "price_per_kwh": t["price_per_kwh"], "total": t["total"], "tx": h}

    # ---------- lecture de l'historique SUR LA CHAÎNE ----------
    def _name_of(self, address):
        for n, a in self.addr.items():
            if a.lower() == address.lower():
                return n
        return "Propriétaire" if address.lower() == self.owner.lower() else address

    def _read_trade(self, i):
        w = self._view("trades", [i])
        return {"id": w[0], "seller": self._name_of(word_to_address(w[1])), "buyer": self._name_of(word_to_address(w[2])),
                "energy_wh": w[3], "price_per_kwh": w[4], "total": w[5], "timestamp": w[6]}

    def get_trades(self):
        return [self._read_trade(i) for i in range(self._view("getTradeCount", [])[0])]

    def get_alerts(self, last=10):
        n = self._view("getAlertCount", [])[0]
        out = []
        for i in range(max(0, n - last), n):
            w = self._view("alerts", [i])
            out.append({"id": w[0], "account": self._name_of(word_to_address(w[1])), "declared_w": w[2],
                        "expected_w": w[3], "timestamp": w[4]})
        return out

    # ---------- explorateur de blocs ----------
    def _reset_cache_if_node_restarted(self):
        """Si le réseau Hardhat a été relancé (chaîne repartie de zéro), on oublie les anciens blocs."""
        c = self._cache
        if not c["blocks"]:
            return
        last = c["blocks"][-1]
        b = self.rpc.call("eth_getBlockByNumber", [hex(last["number"]), False])
        if not b or b["hash"] != last["hash"]:
            c.update(blocks=[], next=None, prev=None, broken=None)

    @property
    def _blocks(self):
        return self._cache["blocks"]

    @property
    def broken_at(self):
        return self._cache["broken"]

    def _sync(self):
        c = self._cache
        latest = int(self.rpc.call("eth_blockNumber"), 16)
        if c["next"] is None:
            c["next"] = max(0, latest - 1500)
        while c["next"] <= latest:
            n = c["next"]
            b = self.rpc.call("eth_getBlockByNumber", [hex(n), True])
            if c["prev"] is not None and b["parentHash"] != c["prev"] and c["broken"] is None:
                c["broken"] = n
            txs = []
            for t in b["transactions"]:
                rc = self.rpc.call("eth_getTransactionReceipt", [t["hash"]])
                method = "Déploiement du contrat" if not t.get("to") else \
                    self.by_selector.get(t["input"][:10], "Transfert / autre")
                txs.append({"hash": t["hash"], "from": checksum(t["from"]),
                            "to": checksum(t["to"]) if t.get("to") else None, "method": method,
                            "ok": rc.get("status") == "0x1", "gas": int(rc["gasUsed"], 16)})
            c["blocks"].append({"number": n, "hash": b["hash"], "parent": b["parentHash"],
                                "time": int(b["timestamp"], 16), "gasUsed": int(b["gasUsed"], 16), "txs": txs})
            c["prev"] = b["hash"]
            c["next"] += 1
        return latest

    def explorer(self, n_blocks=20):
        latest = self._sync()
        names = {a: n for n, a in self.addr.items()}
        label = lambda a: names.get(a, "Propriétaire (compte #0)" if a == self.owner else
                                    "Contrat EnergyP2P" if a == self.contract else a)  # noqa: E731
        blocks = []
        for b in reversed(self._blocks[-n_blocks:]):
            blocks.append({**b, "txs": [{**t, "fromLabel": label(t["from"]), "toLabel": label(t["to"]) if t["to"] else "—"}
                                        for t in b["txs"]]})
        tc = self._view("getTradeCount", [])[0]
        return {
            "enabled": True, "rpc": self.rpc.url, "client": self.client, "chainId": self.chain_id,
            "chainIdHex": hex(self.chain_id), "blockNumber": latest, "contract": self.contract, "owner": self.owner,
            "checked": len(self._blocks), "linked": self.broken_at is None, "brokenAt": self.broken_at,
            "accounts": [{"label": label(a), "address": a, "index": i} for i, a in enumerate(self.accounts[:6])],
            "households": [{"name": n, "address": a, "tokens_milli": self.tokens(n), "energy_wh": self.energy_balance(n),
                            "quota_left_wh": self.remaining_quota(n)} for n, a in self.addr.items()],
            "blocks": blocks,
            "tradeCount": tc,
            "trades": [self._read_trade(i) for i in range(max(0, tc - 12), tc)][::-1],
            "alertCount": self._view("getAlertCount", [])[0],
            "alerts": self.get_alerts(8)[::-1],
        }

    def lookup(self, q):
        """Recherche façon Etherscan : numéro de bloc, hash de transaction ou adresse."""
        q = q.strip()
        if re.fullmatch(r"\d+", q):
            return {"type": "bloc", "data": self.rpc.call("eth_getBlockByNumber", [hex(int(q)), True])}
        if re.fullmatch(r"0x[0-9a-fA-F]{64}", q):
            return {"type": "transaction", "data": self.rpc.call("eth_getTransactionByHash", [q]),
                    "receipt": self.rpc.call("eth_getTransactionReceipt", [q])}
        if re.fullmatch(r"0x[0-9a-fA-F]{40}", q):
            return {"type": "adresse", "label": self._name_of(q) if q.lower() != self.contract.lower() else "Contrat EnergyP2P",
                    "balance_wei": int(self.rpc.call("eth_getBalance", [q, "latest"]), 16),
                    "nonce": int(self.rpc.call("eth_getTransactionCount", [q, "latest"]), 16)}
        return {"type": "erreur", "data": "Entrez un numéro de bloc, un hash de transaction (0x + 64 caractères) ou une adresse."}

    # ---------- pour MetaMask : le dashboard demande les données d'appel à encoder ----------
    def calldata(self, fn, **p):
        if fn == "buyEnergy":
            args = [self.addr[p["seller"]], int(p["wh"]), int(p["price"])]
        elif fn == "declareSurplus":
            args = [int(p["wh"])]
        else:
            raise LedgerError("fonction non proposée")
        return {"to": self.contract, "data": encode_call(self.sigs[fn], args), "chainId": hex(self.chain_id)}
