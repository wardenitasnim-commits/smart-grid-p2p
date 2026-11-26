"""
Dashboard Streamlit - Smart Grid P2P : compteurs temps réel + smart contract + IA + blockchain
Lancement : streamlit run app.py
"""
import time

import pandas as pd
import streamlit as st

from smartgrid.ai_forecast import SolarForecaster
from smartgrid.ledger import make_ledger
from smartgrid.simulation import DEFAULT_FRAUD, PRICE_PER_KWH, TOKEN_SCALE, SmartGrid

st.set_page_config(page_title="Smart Grid P2P", page_icon="☀️", layout="wide")


@st.cache_resource
def load_forecaster():
    return SolarForecaster()  # entraînement une seule fois (quelques secondes)


forecaster = load_forecaster()

st.title("☀️ Plateforme P2P de partage d'énergie solaire")
st.caption("Compteurs intelligents simulés · échanges exécutés par smart contract · blockchain · contrôle par IA")

# ---------------- Barre latérale ----------------
st.sidebar.header("Options de simulation")
use_ai = st.sidebar.checkbox("Activer l'IA (prévision + détection de fraude)", value=True)
use_fraud = st.sidebar.checkbox(
    f"Simuler une fraude ({DEFAULT_FRAUD['household']} déclare ×{DEFAULT_FRAUD['factor']:.0f} "
    f"de {DEFAULT_FRAUD['from']:.0f}h à {DEFAULT_FRAUD['to']:.0f}h)",
    value=False,
)
use_contract = st.sidebar.checkbox("Les échanges sont exécutés par le smart contract", value=True)
quota_kwh = st.sidebar.slider("Quota de vente journalier par foyer (kWh)", 1.0, 20.0, 8.0, 0.5,
                              disabled=not use_contract)
speed = st.sidebar.slider("Vitesse de la lecture automatique (secondes par pas)", 0.1, 1.5, 0.4, 0.1)
options = (use_ai, use_fraud, use_contract, quota_kwh)


def new_grid():
    ledger, msg = (make_ledger(prefer_web3=True) if use_contract else (None, "Mode simple : échanges calculés en Python."))
    st.session_state.ledger_msg = msg
    return SmartGrid(
        forecaster=forecaster if use_ai else None,
        fraud=DEFAULT_FRAUD if use_fraud else None,
        ledger=ledger,
        quota_wh=int(quota_kwh * 1000),
    )


# On repart de zéro si les options changent
if "grid" not in st.session_state or st.session_state.get("options") != options:
    st.session_state.grid = new_grid()
    st.session_state.readings = []
    st.session_state.options = options

grid: SmartGrid = st.session_state.grid
st.sidebar.info(st.session_state.get("ledger_msg", ""))

col_a, col_b, col_c, col_d = st.columns(4)
do_step = col_a.button("▶️ Un pas (30 min)")
do_day = col_b.button("⏩ Journée complète (instantané)")
do_play = col_c.button("🎬 Lecture automatique (temps réel)")
do_reset = col_d.button("🔄 Réinitialiser")

if do_reset:
    st.session_state.grid = new_grid()
    st.session_state.readings = []
    st.rerun()


def render(area):
    """Dessine tout le tableau de bord dans la zone `area` (remplacée à chaque mise à jour)."""
    readings = pd.DataFrame(st.session_state.readings)
    with area.container():
        hour_now = grid.hour
        st.progress(min(1.0, max(0.0, (hour_now - 6) / 14)), text=f"Heure simulée : {int(hour_now):02d}h{int((hour_now % 1) * 60):02d}")

        st.subheader("1. Compteurs intelligents (production / consommation)")
        if readings.empty:
            st.info("Cliquez sur « Un pas », « Journée complète » ou « Lecture automatique » pour démarrer.")
        else:
            left, right = st.columns(2)
            left.markdown("**Production déclarée par les compteurs (kW)**")
            left.line_chart(readings.pivot_table(index="hour", columns="household", values="production_kw"))
            right.markdown("**Consommation (kW)**")
            right.line_chart(readings.pivot_table(index="hour", columns="household", values="consumption_kw"))

        st.subheader("2. Bilan par foyer")
        st.dataframe(pd.DataFrame([{
            "Foyer": h.name, "Panneaux (kWc)": h.panel_kwp,
            "Véhicule électrique": "Oui" if h.has_ev else "Non",
            "Vendu (kWh)": round(h.energy_sold_kwh, 2), "Acheté (kWh)": round(h.energy_bought_kwh, 2),
            "Solde (jetons)": round(h.tokens, 2),
        } for h in grid.households]))

        st.subheader("3. Smart contract")
        if grid.ledger is None:
            st.warning("Mode simple : les échanges sont calculés directement en Python (smart contract désactivé).")
        else:
            st.success(f"Échanges exécutés par : **{grid.ledger.kind}**")
            q = pd.DataFrame([{
                "Foyer": h.name,
                "Quota restant (kWh)": round(grid.ledger.remaining_quota(h.name) / 1000, 2),
                "Solde jetons (contrat)": round(grid.ledger.tokens(h.name) / TOKEN_SCALE, 3),
            } for h in grid.households])
            st.dataframe(q)
            if grid.rejected:
                st.error(f"{len(grid.rejected)} échange(s) refusé(s) par le contrat.")
                st.dataframe(pd.DataFrame(grid.rejected))
            trades = grid.ledger.get_trades()
            st.write(f"Échanges enregistrés dans le contrat : **{len(trades)}**")
            if trades:
                st.dataframe(pd.DataFrame(trades).tail(15))

        st.subheader("4. Intelligence artificielle")
        with st.expander("Qualité du modèle de prévision (jours jamais vus à l'entraînement)"):
            st.write(f"Modèle retenu : **{forecaster.main_name}**")
            st.dataframe(pd.DataFrame(forecaster.metrics).T.round(4))
            st.write(f"Seuil d'alerte : **{forecaster.threshold:.3f} kW/kWc** · "
                     f"fausses alertes estimées : **{forecaster.false_positive_rate:.2%}**")
        if not use_ai:
            st.warning("IA désactivée : aucune vérification des mesures des compteurs.")
        elif not readings.empty:
            comm = readings.groupby("hour")[["production_kw", "expected_kw", "forecast_kw"]].sum()
            comm.columns = ["Mesuré (déclaré)", "Prévu par l'IA (météo mesurée)", "Prévu par l'IA (météo prévue)"]
            st.markdown("**Production totale du quartier : mesures vs prévision IA (kW)**")
            st.line_chart(comm)
            if grid.anomalies:
                st.error(f"{len(grid.anomalies)} mesure(s) suspecte(s) bloquée(s) et inscrite(s) sur la blockchain.")
                st.dataframe(pd.DataFrame(grid.anomalies))
            else:
                st.success("Aucune anomalie détectée.")

        st.subheader("5. Historique immuable (blockchain)")
        st.metric("Intégrité de la chaîne", "✅ Valide" if grid.chain.is_valid() else "❌ Altérée")
        st.write(f"Prix : **{PRICE_PER_KWH} jetons / kWh** · Blocs : **{len(grid.chain.chain)}**")
        if grid.trades:
            st.dataframe(pd.DataFrame(grid.trades).tail(20))


area = st.empty()

if do_step:
    st.session_state.readings.extend(grid.step())
elif do_day:
    st.session_state.readings.extend(grid.run_day())
elif do_play:
    steps_left = int((20 - grid.hour) / grid.step_hours) + 1
    for _ in range(max(1, steps_left)):
        st.session_state.readings.extend(grid.step())
        render(area)
        time.sleep(speed)

render(area)
