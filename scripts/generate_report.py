"""
Génère un rapport HTML autonome (graphiques intégrés) de la simulation, avec la partie IA.
Dépendances : matplotlib, pandas, scikit-learn. Usage : python scripts/generate_report.py
Génère aussi les images PNG dans docs/images/ (utilisées par le README).
"""
import base64
import html
import io
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from smartgrid.ai_forecast import SolarForecaster  # noqa: E402
from smartgrid.experiments import run_scenarios  # noqa: E402
from smartgrid.simulation import DEFAULT_FRAUD, PRICE_PER_KWH, SmartGrid  # noqa: E402

IMG = os.path.join(ROOT, "docs", "images")
os.makedirs(IMG, exist_ok=True)


def save_fig(fig, name):
    fig.savefig(os.path.join(IMG, f"{name}.png"), dpi=130, bbox_inches="tight")
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=110, bbox_inches="tight")
    plt.close(fig)
    return base64.b64encode(buf.getvalue()).decode()


def main(out=os.path.join(ROOT, "docs", "resultats.html")):
    fc = SolarForecaster()
    scen = run_scenarios(fc)
    grid = scen["4. Fraude, avec IA"]["grid"]

    # Journée honnête avec IA : pour les courbes de production/consommation
    honest = SmartGrid(seed=42, forecaster=fc)
    df = pd.DataFrame(honest.run_day())

    # Fig 1 : production / consommation
    fig, axes = plt.subplots(1, 2, figsize=(12, 4))
    for name, g in df.groupby("household"):
        axes[0].plot(g["hour"], g["production_kw"], label=name)
        axes[1].plot(g["hour"], g["consumption_kw"], label=name)
    axes[0].set_title("Production solaire (kW)")
    axes[1].set_title("Consommation (kW)")
    for ax in axes:
        ax.set_xlabel("Heure")
        ax.grid(alpha=0.3)
    axes[0].legend(fontsize=8)
    img1 = save_fig(fig, "fig1_production_consommation")

    # Fig 2 : qualité du modèle IA (prévu vs réel sur jours jamais vus)
    X_te, y_te, pred = fc.test_data
    fig, axes = plt.subplots(1, 2, figsize=(12, 4))
    axes[0].scatter(y_te, pred, s=4, alpha=0.4)
    axes[0].plot([0, 1], [0, 1], "r--", label="prévision parfaite")
    axes[0].set_xlabel("Production réelle (kW/kWc)")
    axes[0].set_ylabel("Production prévue (kW/kWc)")
    axes[0].set_title("Modèle IA : prévu vs réel (données de test)")
    axes[0].legend()
    first_day = slice(0, 29)
    axes[1].plot(X_te[first_day, 0], y_te[first_day], label="Réel")
    axes[1].plot(X_te[first_day, 0], pred[first_day], "--", label="Prévu par l'IA")
    axes[1].set_xlabel("Heure")
    axes[1].set_title("Exemple : un jour de test")
    axes[1].legend()
    img2 = save_fig(fig, "fig2_qualite_modele")

    # Fig 3 : détection de fraude
    fgrid = SmartGrid(seed=42, forecaster=fc, fraud=DEFAULT_FRAUD)
    fdf = pd.DataFrame(fgrid.run_day())
    d = fdf[fdf["household"] == DEFAULT_FRAUD["household"]]
    fig, ax = plt.subplots(figsize=(9, 4))
    ax.plot(d["hour"], d["true_production_kw"], label="Production réelle")
    ax.plot(d["hour"], d["production_kw"], label="Déclarée par le compteur (truquée)")
    ax.plot(d["hour"], d["expected_kw"], "--", label="Attendue selon l'IA")
    fl = d[d["flagged"]]
    ax.scatter(fl["hour"], fl["production_kw"], color="red", zorder=5, label="Alerte IA")
    ax.set_xlabel("Heure")
    ax.set_ylabel("kW")
    ax.set_title(f"Détection de fraude : {DEFAULT_FRAUD['household']}")
    ax.legend(fontsize=8)
    ax.grid(alpha=0.3)
    img3 = save_fig(fig, "fig3_detection_fraude")

    # Fig 4 : gain frauduleux
    labels = list(scen.keys())
    base = scen[labels[0]]["tokens"]
    gains = [scen[k]["tokens"] - base for k in labels]
    fig, ax = plt.subplots(figsize=(9, 3.8))
    ax.bar([l.split(". ")[1] for l in labels], gains, color=["#888", "#888", "#d9534f", "#5cb85c"])
    ax.set_ylabel("Gain illicite de Maison Delta (jetons)")
    ax.set_title("Effet de l'IA sur le gain frauduleux")
    plt.xticks(fontsize=8)
    img4 = save_fig(fig, "fig4_gain_frauduleux")

    # Tableaux HTML
    mrows = "".join(
        f"<tr><td>{html.escape(n)}</td><td>{m['MAE']:.4f}</td><td>{m['RMSE']:.4f}</td><td>{m['R2']:.4f}</td></tr>"
        for n, m in fc.metrics.items()
    )
    srows = "".join(
        f"<tr><td>{html.escape(k)}</td><td>{v['sold_kwh']:.2f}</td><td>{v['tokens']:.2f}</td>"
        f"<td>{v['tokens'] - base:+.2f}</td><td>{v['anomalies']}</td></tr>"
        for k, v in scen.items()
    )
    hrows = "".join(
        f"<tr><td>{html.escape(h.name)}</td><td>{h.panel_kwp}</td>"
        f"<td>{h.energy_sold_kwh:.2f}</td><td>{h.energy_bought_kwh:.2f}</td><td>{h.tokens:.2f}</td></tr>"
        for h in honest.households
    )
    trows = "".join(
        f"<tr><td>{t['block_index']}</td><td>{t['hour']:.1f}h</td><td>{html.escape(t['seller'])}</td>"
        f"<td>{html.escape(t['buyer'])}</td><td>{t['energy_kwh']}</td><td>{t['price_tokens']}</td>"
        f"<td><code>{t['block_hash'][:16]}…</code></td></tr>"
        for t in honest.trades[:40]
    )

    page = f"""<!doctype html><html lang="fr"><head><meta charset="utf-8">
<title>Rapport Smart Grid P2P</title>
<style>
body{{font-family:system-ui,sans-serif;max-width:1000px;margin:2rem auto;padding:0 1rem;color:#1a1a1a}}
table{{border-collapse:collapse;width:100%;margin:1rem 0;font-size:.9rem}}
th,td{{border:1px solid #ddd;padding:.4rem .6rem;text-align:left}} th{{background:#f4f4f4}}
img{{max-width:100%}} .ok{{color:#0a7d2c;font-weight:700}} .ko{{color:#b00020;font-weight:700}}
</style></head><body>
<h1>☀️ Smart Grid P2P : rapport de simulation</h1>
<p>Prix : <b>{PRICE_PER_KWH} jetons/kWh</b> · Blocs (journée honnête) : <b>{len(honest.chain.chain)}</b> ·
Intégrité : <span class="{'ok' if honest.chain.is_valid() else 'ko'}">{'VALIDE' if honest.chain.is_valid() else 'ALTÉRÉE'}</span></p>
<h2>1. Compteurs intelligents</h2><img src="data:image/png;base64,{img1}">
<h2>2. Bilan par foyer (journée honnête)</h2>
<table><tr><th>Foyer</th><th>Panneaux (kWc)</th><th>Vendu (kWh)</th><th>Acheté (kWh)</th><th>Solde (jetons)</th></tr>{hrows}</table>
<h2>3. IA : prévision de la production</h2>
<table><tr><th>Modèle</th><th>MAE (kW/kWc)</th><th>RMSE</th><th>R²</th></tr>{mrows}</table>
<p>Seuil d'alerte : {fc.threshold:.3f} kW/kWc · faux positifs : {fc.false_positive_rate:.2%}</p>
<img src="data:image/png;base64,{img2}">
<h2>4. IA : détection de fraude</h2><img src="data:image/png;base64,{img3}">
<table><tr><th>Scénario</th><th>Vendu par Delta (kWh)</th><th>Solde Delta</th><th>Gain vs honnête</th><th>Alertes IA</th></tr>{srows}</table>
<img src="data:image/png;base64,{img4}">
<h2>5. Historique des échanges (40 premiers)</h2>
<table><tr><th>Bloc</th><th>Heure</th><th>Vendeur</th><th>Acheteur</th><th>kWh</th><th>Jetons</th><th>Hash</th></tr>{trows}</table>
</body></html>"""
    with open(out, "w", encoding="utf-8") as f:
        f.write(page)
    print("Rapport généré :", out, "| figures dans docs/images/")


if __name__ == "__main__":
    main()
