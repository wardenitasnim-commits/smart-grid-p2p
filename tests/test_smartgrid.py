"""
Tests automatiques du projet Smart Grid P2P.

Lancer :  python tests/test_smartgrid.py      (ou :  python -m pytest tests)
Résultat attendu : une ligne OK par test, puis « Tous les tests passent ».
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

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


if __name__ == "__main__":
    n = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            n += 1
            print(f"OK  {name}")
    print(f"Tous les tests passent ✅  ({n} tests)")
