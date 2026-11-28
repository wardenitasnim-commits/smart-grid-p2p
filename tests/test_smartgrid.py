"""
Tests automatiques du projet Smart Grid P2P.

Lancer :  python tests/test_smartgrid.py      (ou :  python -m pytest tests)
Résultat attendu : une ligne OK par test, puis « Tous les tests passent ».
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from smartgrid.ai_forecast import NAME_LINEAR, NAME_MEAN, SolarForecaster
from smartgrid.experiments import run_scenarios
from smartgrid.ledger import LedgerError, PythonLedger
from smartgrid.simulation import DEFAULT_FRAUD, TOKEN_SCALE, SmartGrid
from smartgrid.webapi import Session

FORECASTER = SolarForecaster()


# --------------------------------------------------------------------------
# 1. Simulation et blockchain
# --------------------------------------------------------------------------
def test_conservation_energie_et_jetons():
    """Rien ne se crée, rien ne se perd : énergie vendue = énergie achetée, jetons constants."""
    g = SmartGrid()
    g.run_day()
    vendu = sum(h.energy_sold_kwh for h in g.households)
    achete = sum(h.energy_bought_kwh for h in g.households)
    assert abs(vendu - achete) < 1e-6, "l'énergie vendue doit égaler l'énergie achetée"
    assert abs(sum(h.tokens for h in g.households) - 4 * 1000.0) < 1e-6, "les jetons doivent être conservés"


def test_chaine_valide_puis_altere():
    """La blockchain détecte la modification d'un ancien bloc."""
    g = SmartGrid()
    g.run_day()
    assert g.chain.is_valid()
    g.chain.chain[5]["data"]["energy_kwh"] = 999  # tentative de fraude
    assert not g.chain.is_valid(), "une modification doit être détectée"


# --------------------------------------------------------------------------
# 2. Intelligence artificielle
# --------------------------------------------------------------------------
def test_ia_meilleure_que_les_baselines():
    """Le modèle retenu bat le modèle sans météo et la régression linéaire."""
    m = FORECASTER.metrics
    main = m[FORECASTER.main_name]
    assert main["R2"] > 0.99
    assert main["MAE"] < m[NAME_MEAN]["MAE"], "l'IA doit battre le modèle sans météo"
    assert main["MAE"] < m[NAME_LINEAR]["MAE"]


def test_peu_de_faux_positifs():
    """Le seuil d'alerte ne doit presque jamais accuser un foyer honnête."""
    assert FORECASTER.false_positive_rate < 0.01


def test_fraude_detectee_et_neutralisee():
    """Sans IA la fraude rapporte ; avec IA elle est détectée et son gain quasi annulé."""
    r = run_scenarios(FORECASTER)
    honnete = r["1. Sans fraude, sans IA"]
    assert r["2. Sans fraude, avec IA"]["anomalies"] == 0, "aucune fausse alerte sur des foyers honnêtes"
    gain_sans_ia = r["3. Fraude, sans IA"]["tokens"] - honnete["tokens"]
    gain_avec_ia = r["4. Fraude, avec IA"]["tokens"] - honnete["tokens"]
    assert gain_sans_ia > 5, "sans IA, la fraude doit rapporter de l'argent"
    assert r["4. Fraude, avec IA"]["anomalies"] > 0, "l'IA doit détecter la fraude"
    assert gain_avec_ia < 0.1 * gain_sans_ia, "l'IA doit annuler l'essentiel du gain frauduleux"
    assert all(v["chain_valid"] for v in r.values())


def test_repli_sans_scikit_learn():
    """Le projet doit marcher même sans scikit-learn (ex. bloqué par Windows)."""
    fc = SolarForecaster(use_sklearn=False)
    assert "repli" in fc.main_name
    assert fc.metrics[fc.main_name]["R2"] > 0.99
    assert fc.false_positive_rate < 0.01
    r = run_scenarios(fc)
    assert r["2. Sans fraude, avec IA"]["anomalies"] == 0
    assert r["4. Fraude, avec IA"]["anomalies"] > 0


# --------------------------------------------------------------------------
# 3. Smart contract (règles reproduites dans PythonLedger, identiques à EnergyP2P.sol)
# --------------------------------------------------------------------------
def test_contrat_execute_les_echanges():
    """Chaque échange passe par le contrat, qui conserve les jetons."""
    L = PythonLedger()
    g = SmartGrid(seed=42, ledger=L)
    g.run_day()
    assert len(L.get_trades()) == len(g.trades) > 0, "chaque échange doit passer par le contrat"
    assert sum(L.tokens(h.name) for h in g.households) == 4000 * TOKEN_SCALE, "jetons conservés dans le contrat"
    assert all(abs(h.tokens - L.tokens(h.name) / TOKEN_SCALE) < 1e-9 for h in g.households), "soldes = soldes du contrat"
    assert g.chain.is_valid()


def test_quota_journalier_respecte():
    """Aucun vendeur ne dépasse son quota journalier."""
    g = SmartGrid(seed=42, ledger=PythonLedger(), quota_wh=3000)
    g.run_day()
    assert all(h.energy_sold_kwh <= 3.0 + 1e-9 for h in g.households), "aucun vendeur ne dépasse son quota"
    assert max(h.energy_sold_kwh for h in g.households) > 2.9, "le quota doit réellement limiter les ventes"


def test_contrat_refuse_les_echanges_invalides():
    """Quota dépassé, auto-achat et quantité nulle sont refusés (équivalent d'un revert)."""
    L = PythonLedger()
    L.register("V", 1000, 1000)
    L.register("A", 1000, 0)
    L.declare_surplus("V", 5000)
    for args in [("A", "V", 2000, 15),   # quota dépassé (1000 Wh max)
                 ("A", "A", 100, 15),    # auto-achat
                 ("A", "V", 0, 15)]:     # quantité nulle
        try:
            L.buy(*args)
            raise AssertionError(f"aurait dû être refusé : {args}")
        except LedgerError:
            pass
    L.buy("A", "V", 1000, 15)            # dans le quota : accepté (15 jetons)
    assert L.tokens("A") == 985 and L.tokens("V") == 1015


def test_pas_d_echange_gratuit():
    """Le comptage en milli-jetons évite qu'un petit échange soit gratuit à cause de l'arrondi."""
    g = SmartGrid(seed=42, ledger=PythonLedger())
    g.run_day()
    gratuits = [x for x in g.trades if x["energy_kwh"] > 0 and x["price_tokens"] == 0]
    assert not gratuits, "un échange d'énergie ne doit jamais être gratuit à cause d'un arrondi"


def test_api_web_reflete_la_simulation_python():
    """Le dashboard affiche EXACTEMENT les données de SmartGrid : même journée, mêmes échanges, mêmes soldes."""
    s = Session(FORECASTER, lambda: (PythonLedger(), "test"))
    s.reset(ai=True, fraud=True, quota_kwh=8.0)
    s.day()
    st = s.state()
    ref = SmartGrid(seed=42, forecaster=FORECASTER, fraud=DEFAULT_FRAUD, ledger=PythonLedger(), quota_wh=8000)
    ref.run_day()
    assert len(st["trades"]) == len(ref.trades) > 0
    assert len(st["anomalies"]) == len(ref.anomalies) > 0
    assert [h["tokens_milli"] for h in st["households"]] == [round(h.tokens * TOKEN_SCALE) for h in ref.households]
    assert st["valid"] and st["bad"] == -1
    s.tamper()
    assert not s.state()["valid"], "la falsification doit être visible dans l'état publié"


def test_web3_optionnel():
    """Teste le VRAI contrat Solidity si web3 et py-solc-x sont installés (sinon test ignoré)."""
    try:
        from smartgrid.ledger import Web3Ledger
        L = Web3Ledger()
    except Exception as e:
        print(f"    (ignoré : web3/solc indisponible : {type(e).__name__})")
        return
    g = SmartGrid(seed=42, ledger=L, quota_wh=20000)
    g.run_day()
    assert len(L.get_trades()) == len(g.trades) > 0
    assert sum(L.tokens(h.name) for h in g.households) == 4000 * TOKEN_SCALE


# --------------------------------------------------------------------------
# 4. Liaison avec la blockchain (réseau Hardhat) : module smartgrid/chain.py
# --------------------------------------------------------------------------
def test_keccak_et_abi():
    """keccak256 = le hachage d'Ethereum : vecteurs de référence connus, encodage ABI, adresse EIP-55."""
    import hashlib
    from smartgrid.chain import checksum, encode_call, keccak256, selector
    assert keccak256(b"").hex() == "c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470"
    assert selector("transfer(address,uint256)").hex() == "a9059cbb"        # sélecteur ERC-20 bien connu
    data = os.urandom(300)                                                   # plusieurs blocs : même permutation que SHA3
    assert keccak256(data, _pad=0x06) == hashlib.sha3_256(data).digest()
    assert encode_call("baz(uint32,bool)", [69, True]) == (                  # exemple de la doc Solidity
        "0xcdcd77c0" + "45".rjust(64, "0") + "1".rjust(64, "0"))
    assert checksum("0xf39fd6e51aad88f6f4ce6ab8827279cfffb92266") == "0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266"


def _chain_day(url, artifact, fraud=False):
    from smartgrid.chain import ChainLedger
    L = ChainLedger(url, artifact)
    g = SmartGrid(seed=42, forecaster=FORECASTER, fraud=DEFAULT_FRAUD if fraud else None, ledger=L, quota_wh=8000)
    g.run_day()
    return L, g


def test_ledger_blockchain_identique_au_python():
    """Mêmes échanges et mêmes soldes que PythonLedger, mais chaque opération est une transaction minée dans un bloc."""
    from mock_node import MockNode, fake_artifact_file
    node = MockNode()
    url = node.start()
    try:
        L, g = _chain_day(url, fake_artifact_file())
        ref = SmartGrid(seed=42, forecaster=FORECASTER, ledger=PythonLedger(), quota_wh=8000)
        ref.run_day()
        assert len(g.trades) == len(ref.trades) > 0
        assert [h.tokens for h in g.households] == [h.tokens for h in ref.households]
        assert len(L.get_trades()) == len(g.trades), "l'historique lu SUR LA CHAÎNE doit contenir tous les échanges"
        assert all(t["tx"].startswith("0x") and len(t["tx"]) == 66 for t in g.trades), "chaque échange a un hash de transaction"
        assert len(node.blocks) > len(g.trades), "au moins un bloc par échange"
    finally:
        node.stop()


def test_explorateur_et_alertes_sur_la_chaine():
    """L'explorateur lit blocs et transactions ; les fraudes sont inscrites dans la blockchain."""
    from mock_node import MockNode, fake_artifact_file
    node = MockNode()
    url = node.start()
    try:
        L, g = _chain_day(url, fake_artifact_file(), fraud=True)
        ex = L.explorer()
        assert ex["enabled"] and ex["linked"] and ex["checked"] == len(node.blocks)
        assert ex["tradeCount"] == len(g.trades) and ex["alertCount"] == len(g.anomalies) > 0
        assert ex["alerts"][0]["account"] == "Maison Delta"
        assert {"buyEnergy", "declareSurplus", "reportFraud"} <= {t["method"] for b in ex["blocks"] for t in b["txs"]} | \
            {t["method"] for b in L._blocks for t in b["txs"]}
        assert L.lookup(str(ex["blockNumber"]))["type"] == "bloc"
        assert L.lookup(ex["blocks"][0]["txs"][0]["hash"])["type"] == "transaction"
        cd = L.calldata("buyEnergy", seller="Maison Alpha", wh=2000, price=15000)
        assert cd["to"] == L.contract and cd["data"].startswith("0x") and cd["chainId"] == "0x7a69"
    finally:
        node.stop()


def test_contrat_refuse_sur_la_chaine():
    """Un achat qui dépasse le quota est annulé par le contrat : l'erreur remonte avec le message du contrat."""
    from mock_node import MockNode, fake_artifact_file
    from smartgrid.chain import ChainLedger
    node = MockNode()
    url = node.start()
    try:
        L = ChainLedger(url, fake_artifact_file())
        L.register("A", 1_000_000, 3000)
        L.register("B", 1_000_000, 0)
        L.declare_surplus("A", 10_000)
        try:
            L.buy("B", "A", 5000, 15000)
        except LedgerError as e:
            assert "Quota journalier depasse" in str(e)
        else:
            raise AssertionError("le dépassement de quota aurait dû être refusé")
        assert L.tokens("A") == 1_000_000, "un achat refusé ne modifie rien"
    finally:
        node.stop()


def test_chain_hardhat_reel():
    """Test avec le VRAI réseau Hardhat et le VRAI contrat Solidity (ignoré si le réseau n'est pas lancé)."""
    from smartgrid.chain import ChainLedger, ChainUnavailable
    try:
        L = ChainLedger()
    except ChainUnavailable as e:
        print(f"    (ignoré : {str(e).split('(')[0].strip()})")
        return
    g = SmartGrid(seed=42, forecaster=FORECASTER, fraud=DEFAULT_FRAUD, ledger=L, quota_wh=8000)
    g.run_day()
    assert len(L.get_trades()) == len(g.trades) > 0
    assert L.get_alerts() and L.explorer()["linked"]
    assert sum(L.tokens(h.name) for h in g.households) == 4000 * TOKEN_SCALE
    print(f"    (réseau réel : {len(g.trades)} échanges et {len(g.anomalies)} alertes inscrits dans la blockchain, contrat {L.contract})")


if __name__ == "__main__":
    n = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            n += 1
            print(f"OK  {name}")
    print(f"Tous les tests passent ✅  ({n} tests)")
