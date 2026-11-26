"""
Expériences : mesure l'apport de l'IA face à une fraude de compteur.
Usage : python -m smartgrid.experiments
"""
from .ai_forecast import SolarForecaster
from .simulation import DEFAULT_FRAUD, SmartGrid


def run_scenarios(forecaster, fraud=DEFAULT_FRAUD):
    scenarios = [
        ("1. Sans fraude, sans IA", None, None),
        ("2. Sans fraude, avec IA", None, forecaster),
        ("3. Fraude, sans IA", fraud, None),
        ("4. Fraude, avec IA", fraud, forecaster),
    ]
    results = {}
    for label, fr, fc in scenarios:
        grid = SmartGrid(seed=42, forecaster=fc, fraud=fr)
        grid.run_day()
        target = next(h for h in grid.households if h.name == fraud["household"])
        results[label] = {
            "tokens": target.tokens,
            "sold_kwh": target.energy_sold_kwh,
            "anomalies": len(grid.anomalies),
            "trades": len(grid.trades),
            "chain_valid": grid.chain.is_valid(),
            "grid": grid,
        }
    return results


if __name__ == "__main__":
    fc = SolarForecaster()
    print("Qualité du modèle (jours jamais vus) :")
    for name, m in fc.metrics.items():
        print(f"  {name:34s} MAE={m['MAE']:.4f}  RMSE={m['RMSE']:.4f}  R2={m['R2']:.4f}")
    print(f"Sigma des erreurs = {fc.sigma:.4f} | seuil = {fc.threshold:.4f} kW/kWc "
          f"| faux positifs = {fc.false_positive_rate:.2%}")
    print("Importance des variables :", {k: round(v, 3) for k, v in fc.feature_importance.items()})
    print()
    for label, r in run_scenarios(fc).items():
        print(f"{label:28s} Delta: vendu={r['sold_kwh']:6.2f} kWh  solde={r['tokens']:8.2f}  "
              f"anomalies={r['anomalies']:2d}  chaîne valide={r['chain_valid']}")
