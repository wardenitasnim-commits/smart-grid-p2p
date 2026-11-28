"""
Faux nœud Ethereum (JSON-RPC) pour tester smartgrid/chain.py SANS Hardhat.

Il parle le même protocole que Hardhat (eth_sendTransaction, eth_call, eth_getBlockByNumber...),
mine un bloc par transaction, et applique les règles du contrat avec PythonLedger.
Ce n'est PAS une EVM : il sert à vérifier l'encodage ABI, le protocole et la logique du dashboard.
Le vrai contrat Solidity est testé dans Remix et sur Hardhat (voir test_chain_hardhat_reel).
"""
import hashlib
import json
import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from smartgrid.chain import checksum, decode_words, selector, word_to_address  # noqa: E402
from smartgrid.ledger import LedgerError, PythonLedger  # noqa: E402

# (nom, types d'entrée) du contrat : sert à générer un faux « artifact » comme celui de Hardhat
FUNCS = [
    ("registerHousehold", ["address", "string", "uint256", "uint256"]), ("declareSurplus", ["uint256"]),
    ("buyEnergy", ["address", "uint256", "uint256"]), ("resetDay", []), ("reportFraud", ["address", "uint256", "uint256"]),
    ("remainingQuotaWh", ["address"]), ("tokenBalanceOf", ["address"]), ("energyBalanceOf", ["address"]),
    ("getTradeCount", []), ("getAlertCount", []), ("trades", ["uint256"]), ("alerts", ["uint256"]),
]


def fake_artifact_file():
    abi = [{"type": "function", "name": n, "inputs": [{"type": t} for t in ts]} for n, ts in FUNCS]
    f = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
    json.dump({"abi": abi, "bytecode": "0x6080"}, f)
    f.close()
    return f.name


def _w(n):
    return int(n).to_bytes(32, "big").hex()


class MockNode:
    def __init__(self):
        self.accounts = ["0x" + hashlib.sha256(bytes([i])).hexdigest()[:40] for i in range(20)]
        self.blocks = [{"hash": "0x" + "00" * 32, "parent": "0x" + "00" * 32, "txs": []}]
        self.receipts = {}
        self.L = PythonLedger()
        self.names, self.contract = {}, None
        self.sel = {"0x" + selector(f"{n}({','.join(ts)})").hex(): n for n, ts in FUNCS}
        self.server = None

    # ---------- minage ----------
    def _mine(self, tx, ok, contract_address=None):
        prev = self.blocks[-1]["hash"]
        n = len(self.blocks)
        h = "0x" + hashlib.sha256(f"{prev}{n}{tx['hash']}".encode()).hexdigest()
        self.blocks.append({"hash": h, "parent": prev, "txs": [tx]})
        self.receipts[tx["hash"]] = {"status": "0x1" if ok else "0x0", "gasUsed": hex(50000), "contractAddress": contract_address}

    def _tx_hash(self):
        return "0x" + hashlib.sha256(f"tx{len(self.receipts)}".encode()).hexdigest()

    def send(self, p):
        tx = {"hash": self._tx_hash(), "from": p["from"], "to": p.get("to"), "input": p["data"]}
        if not p.get("to"):
            self.contract = "0x" + hashlib.sha256(b"contract").hexdigest()[:40]
            self._mine(tx, True, self.contract)
            return tx["hash"]
        name = self.sel[p["data"][:10]]
        w = decode_words("0x" + p["data"][10:])
        who = {a.lower(): n for n, a in self.names.items()}
        try:
            L = self.L
            if name == "registerHousehold":
                raw = bytes.fromhex(p["data"][10:])
                off = w[1]
                ln = int.from_bytes(raw[off:off + 32], "big")
                nm = raw[off + 32: off + 32 + ln].decode()
                self.names[nm] = word_to_address(w[0])
                L.register(nm, w[2], w[3])
            elif name == "declareSurplus":
                L.declare_surplus(who[p["from"].lower()], w[0])
            elif name == "buyEnergy":
                L.buy(who[p["from"].lower()], who[word_to_address(w[0])], w[1], w[2])
            elif name == "resetDay":
                L.reset_day()
            elif name == "reportFraud":
                L.report_fraud(who[word_to_address(w[0])], w[1], w[2])
        except LedgerError as e:
            self._mine(tx, False)
            raise RuntimeError(f"Error: VM Exception while processing transaction: reverted with reason string '{e}'")
        self._mine(tx, True)
        return tx["hash"]

    def call(self, p):
        name = self.sel[p["data"][:10]]
        w = decode_words("0x" + p["data"][10:])
        L = self.L
        who = {a.lower(): n for n, a in self.names.items()}
        addr = lambda n: "0" * 24 + self.names[n][2:].lower()  # noqa: E731
        if name == "remainingQuotaWh":
            return "0x" + _w(L.remaining_quota(who[word_to_address(w[0])]))
        if name == "tokenBalanceOf":
            return "0x" + _w(L.tokens(who[word_to_address(w[0])]))
        if name == "energyBalanceOf":
            return "0x" + _w(L.energy_balance(who[word_to_address(w[0])]))
        if name == "getTradeCount":
            return "0x" + _w(len(L.trades))
        if name == "getAlertCount":
            return "0x" + _w(len(L.alerts))
        if name == "trades":
            t = L.trades[w[0]]
            return "0x" + _w(t["id"]) + addr(t["seller"]) + addr(t["buyer"]) + _w(t["energy_wh"]) + _w(t["price_per_kwh"]) + _w(t["total"]) + _w(0)
        if name == "alerts":
            a = L.alerts[w[0]]
            return "0x" + _w(a["id"]) + addr(a["account"]) + _w(a["declared_w"]) + _w(a["expected_w"]) + _w(0)
        raise KeyError(name)

    def block(self, n, full):
        b = self.blocks[n]
        return {"number": hex(n), "hash": b["hash"], "parentHash": b["parent"], "timestamp": hex(1700000000 + n),
                "gasUsed": hex(50000 * len(b["txs"])), "transactions": b["txs"]}

    # ---------- serveur ----------
    def handle(self, m, p):
        if m == "eth_accounts": return self.accounts
        if m == "eth_chainId": return "0x7a69"
        if m == "web3_clientVersion": return "MockNode/1.0 (test)"
        if m == "eth_blockNumber": return hex(len(self.blocks) - 1)
        if m == "eth_getBlockByNumber": return self.block(int(p[0], 16), p[1])
        if m == "eth_getTransactionReceipt": return self.receipts.get(p[0])
        if m == "eth_getTransactionByHash":
            return next((t for b in self.blocks for t in b["txs"] if t["hash"] == p[0]), None)
        if m == "eth_sendTransaction": return self.send(p[0])
        if m == "eth_call": return self.call(p[0])
        raise KeyError(m)

    def start(self):
        node = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                try:
                    out = {"jsonrpc": "2.0", "id": req["id"], "result": node.handle(req["method"], req.get("params", []))}
                except RuntimeError as e:
                    out = {"jsonrpc": "2.0", "id": req["id"], "error": {"code": -32603, "message": str(e)}}
                body = json.dumps(out).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return f"http://127.0.0.1:{self.server.server_port}"

    def stop(self):
        self.server.shutdown()
