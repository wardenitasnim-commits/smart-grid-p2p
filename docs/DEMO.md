# Scénario de démonstration (public)

Durée : 8 à 10 minutes. Préparer avant : dossier ouvert dans VS Code, `python scripts/serve_dashboard.py` lancé dans un terminal, http://localhost:8000 ouvert dans le navigateur.

| # | Action | Ce qu'on montre |
|---|---|---|
| 1 | Ouvrir http://localhost:8000, cliquer **Journée complète** (le terminal montre les appels Python) | 4 foyers, échanges, soldes, blockchain valide |
| 2 | Cocher **Simuler une fraude** puis décocher **IA** → rejouer | Maison Delta gagne plus d'argent sans être détectée |
| 3 | Recocher **IA** → rejouer | Alertes IA, gain frauduleux annulé |
| 4 | Baisser le **quota** à 3 kWh → rejouer | Le contrat limite les ventes |
| 5 | **Falsifier un ancien échange** | La chaîne devient invalide |
| 6 | Terminal : `python scripts/demo_console.py --fraud` | La même chose en temps réel, côté Python |
| 7 | Terminal : `python tests/test_smartgrid.py` | 12 tests OK |
| 8 | Remix : `buyEnergy` au-delà du quota | Revert « Quota journalier depasse » |
| 9 | Parcours du code | `simulation.py` (`step`), `EnergyP2P.sol` (`buyEnergy`), `ai_forecast.py` |
