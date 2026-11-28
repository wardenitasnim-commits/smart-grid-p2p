"""
Démo en console sur la VRAIE blockchain (réseau Hardhat) : un déploiement, une journée, l'historique lu sur la chaîne.

    1) terminal A :  npx hardhat compile  puis  npx hardhat node
    2) terminal B :  python scripts/chain_demo.py            (ou  --fraud  pour la fraude de Maison Delta)
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from smartgrid.ai_forecast import SolarForecaster  # noqa: E402
from smartgrid.chain import DEFAULT_RPC, ChainLedger, ChainUnavailable  # noqa: E402
from smartgrid.simulation import DEFAULT_FRAUD, TOKEN_SCALE, SmartGrid  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rpc", default=DEFAULT_RPC)
    ap.add_argument("--fraud", action="store_true")
    ap.add_argument("--quota-kwh", type=float, default=8.0)
    a = ap.parse_args()
    try:
        L = ChainLedger(a.rpc)
    except ChainUnavailable as e:
        print("❌", e)
        return 1
    print(f"✅ Réseau : {L.client} · chainId {L.chain_id} · {a.rpc}")
    print(f"✅ Contrat EnergyP2P déployé à l'adresse {L.contract}")
    print(f"   (transaction de déploiement : {L.deploy_tx})\n")
    g = SmartGrid(seed=42, forecaster=SolarForecaster(), fraud=DEFAULT_FRAUD if a.fraud else None,
                  ledger=L, quota_wh=int(a.quota_kwh * 1000))
    g.run_day()
    print(f"Journée simulée : {len(g.trades)} échanges exécutés par le contrat, {len(g.anomalies)} alertes de fraude.\n")
    print("Derniers échanges (hash de transaction réel) :")
    for t in g.trades[-5:]:
        print(f"  {t['seller']:<18} -> {t['buyer']:<18} {t['energy_kwh']:.3f} kWh   tx {t['tx'][:18]}…")
    ex = L.explorer()
    print(f"\nExplorateur : dernier bloc #{ex['blockNumber']}, {ex['checked']} blocs vérifiés (chaîne liée : {ex['linked']})")
    print(f"Historique LU SUR LA CHAÎNE : {ex['tradeCount']} échanges, {ex['alertCount']} alertes de fraude")
    for al in ex["alerts"][:3]:
        print(f"  alerte #{al['id']} : {al['account']} déclare {al['declared_w']} W, plausible {al['expected_w']} W")
    print("\nSoldes (jetons) lus dans le contrat :")
    for h in g.households:
        print(f"  {h.name:<18} {L.tokens(h.name) / TOKEN_SCALE:>9.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
