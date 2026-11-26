"""
Démo en console, en temps réel : une journée complète, pas de 30 minutes par pas de 30 minutes.

Fonctionne avec numpy seul (scikit-learn est optionnel : repli automatique).

Exemples :
    python scripts/demo_console.py                       # journée honnête, IA active
    python scripts/demo_console.py --fraud               # Maison Delta triche, l'IA la détecte
    python scripts/demo_console.py --fraud --no-ai       # la fraude passe inaperçue
    python scripts/demo_console.py --quota-kwh 3         # les quotas du contrat limitent les ventes
    python scripts/demo_console.py --manual              # un pas à chaque appui sur Entrée
    python scripts/demo_console.py --fraud --tamper      # + falsification d'un bloc à la fin
    python scripts/demo_console.py --web3                # vrai smart contract (si web3 installé)
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from smartgrid.ai_forecast import SolarForecaster  # noqa: E402
from smartgrid.ledger import make_ledger  # noqa: E402
from smartgrid.simulation import DEFAULT_FRAUD, PRICE_PER_KWH, TOKEN_SCALE, SmartGrid  # noqa: E402

try:  # accents et symboles corrects dans la console Windows
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
os.system("")  # active les couleurs ANSI dans le terminal Windows

C = {"r": "\033[91m", "g": "\033[92m", "y": "\033[93m", "b": "\033[94m", "c": "\033[96m", "d": "\033[2m", "B": "\033[1m", "0": "\033[0m"}


def col(text, k):
    return f"{C[k]}{text}{C['0']}" if USE_COLOR else str(text)


def hhmm(h):
    return f"{int(h):02d}h{int(round((h % 1) * 60)):02d}"


def main():
    global USE_COLOR
    ap = argparse.ArgumentParser(description="Démo console Smart Grid P2P")
    ap.add_argument("--fraud", action="store_true", help=f"{DEFAULT_FRAUD['household']} double sa production déclarée de 11h à 14h")
    ap.add_argument("--no-ai", action="store_true", help="désactive le contrôle par IA")
    ap.add_argument("--no-contract", action="store_true", help="calcule les échanges en Python, sans passer par le contrat")
    ap.add_argument("--web3", action="store_true", help="utilise le vrai smart contract Solidity (si web3 est installé)")
    ap.add_argument("--quota-kwh", type=float, default=8.0, help="quota de vente journalier par foyer (défaut : 8)")
    ap.add_argument("--speed", type=float, default=0.6, help="secondes entre deux pas (défaut : 0.6)")
    ap.add_argument("--manual", action="store_true", help="avance d'un pas à chaque appui sur Entrée")
    ap.add_argument("--tamper", action="store_true", help="falsifie un bloc à la fin pour montrer la détection")
    ap.add_argument("--no-color", action="store_true")
    a = ap.parse_args()
    USE_COLOR = not a.no_color

    print(col("☀️  SMART GRID P2P : démo en temps réel", "B"))
    forecaster = None
    if not a.no_ai:
        print(col("Entraînement de l'IA...", "d"), end=" ", flush=True)
        t = time.time()
        forecaster = SolarForecaster()
        print(col(f"prêt en {time.time() - t:.1f} s", "d"))
        print(f"  Modèle : {forecaster.main_name}")
        m = forecaster.metrics[forecaster.main_name]
        print(f"  Qualité sur jours jamais vus : R² = {m['R2']:.4f} | seuil d'alerte = {forecaster.threshold:.3f} kW/kWc")
    ledger, msg = (None, "Échanges calculés en Python (sans contrat).") if a.no_contract else make_ledger(prefer_web3=a.web3)
    if not a.no_contract and not a.web3:
        msg = "Règles du smart contract (PythonLedger). Ajoutez --web3 pour le vrai contrat Solidity."
    print(f"  Registre : {msg}")
    print(f"  Fraude simulée : {'OUI (' + DEFAULT_FRAUD['household'] + ' ×2, 11h-14h)' if a.fraud else 'non'} | quota : {a.quota_kwh} kWh/jour/foyer\n")

    grid = SmartGrid(seed=42, forecaster=forecaster, fraud=DEFAULT_FRAUD if a.fraud else None,
                     ledger=ledger, quota_wh=int(a.quota_kwh * 1000))
    n_tr = n_an = n_rej = 0
    steps = int((20 - 6) / grid.step_hours) + 1
    for _ in range(steps):
        snap = grid.step()
        h = snap[0]["hour"]
        print(col(f"━━ {hhmm(h)} ", "B") + col(f"nuages {snap[0]['cloud'] * 100:3.0f} %  {snap[0]['temp']:.0f} °C", "d"))
        for s in snap:
            net = s["net_kwh"] * 2  # kW
            tag = col("surplus", "g") if net > 0 else col("besoin ", "y")
            flag = col("  ⚠ déclaré " + f"{s['production_kw']:.2f} kW", "r") if s["flagged"] else ""
            print(f"   {s['household']:<18} prod {s['production_kw']:5.2f} kW | conso {s['consumption_kw']:5.2f} kW | {tag} {abs(net):5.2f} kW{flag}")
        for e in grid.anomalies[n_an:]:
            print(col(f"   🚨 ALERTE IA : {e['household']} déclare {e['reported_kw']} kW, attendu {e['expected_kw']} kW → mesure bloquée, inscrite dans la blockchain", "r"))
        for t in grid.trades[n_tr:]:
            tx = f" (contrat {t['tx']})" if "tx" in t else ""
            print(col(f"   ⚡ {t['seller']} → {t['buyer']} : {t['energy_kwh']:.3f} kWh = {t['price_tokens']:.3f} jetons, bloc #{t['block_index']}{tx}", "c"))
        for r in grid.rejected[n_rej:]:
            print(col(f"   ⛔ Contrat : échange refusé ({r['reason']})", "y"))
        n_tr, n_an, n_rej = len(grid.trades), len(grid.anomalies), len(grid.rejected)
        if a.manual:
            input(col("   [Entrée] pas suivant ", "d"))
        else:
            time.sleep(a.speed)

    print(col("\n══════════ BILAN DE LA JOURNÉE ══════════", "B"))
    print(f"{'Foyer':<20}{'Vendu (kWh)':>12}{'Acheté (kWh)':>14}{'Solde (jetons)':>16}")
    for h in grid.households:
        print(f"{h.name:<20}{h.energy_sold_kwh:>12.2f}{h.energy_bought_kwh:>14.2f}{h.tokens:>16.2f}")
    print(f"\nÉchanges : {len(grid.trades)} | alertes IA : {len(grid.anomalies)} | refus du contrat : {len(grid.rejected)} | blocs : {len(grid.chain.chain)}")
    print("Énergie vendue = énergie achetée :", col("OUI" if abs(sum(h.energy_sold_kwh for h in grid.households) - sum(h.energy_bought_kwh for h in grid.households)) < 1e-6 else "NON", "g"))
    print("Jetons conservés (4 × 1000)      :", col("OUI" if abs(sum(h.tokens for h in grid.households) - 4000) < 1e-6 else "NON", "g"))
    print("Blockchain valide                :", col("OUI ✅" if grid.chain.is_valid() else "NON ❌", "g" if grid.chain.is_valid() else "r"))

    if a.tamper:
        b = next(b for b in grid.chain.chain if b["data"].get("type") == "trade")
        print(col(f"\n✏️  Le tricheur modifie l'ancien bloc #{b['index']} : {b['data']['energy_kwh']} kWh → 999 kWh (sans recalculer les hash)", "y"))
        b["data"]["energy_kwh"] = 999
        ok = grid.chain.is_valid()
        print("Blockchain valide                :", col("OUI ✅" if ok else "NON ❌ → la falsification est détectée", "g" if ok else "r"))


if __name__ == "__main__":
    USE_COLOR = True
    main()
