# Scénario de démonstration (public)

Durée : 10 à 12 minutes.

**Avant :** terminal A `npx hardhat node` (laisser ouvert) ; terminal B `python scripts/serve_dashboard.py` (venv activé) ; http://localhost:8000 ouvert ; MetaMask sur *Hardhat Localhost* avec le compte de Beta importé ; Remix ouvert (Environment : Browser Extension → MetaMask).

| # | Action | Ce qu'on montre |
|---|---|---|
| 1 | Dashboard : barre réseau, cliquer **Journée complète** | 4 foyers, échanges, soldes ; la barre indique « Hardhat », le contrat est déployé |
| 2 | Section **Explorateur** | blocs, transactions (de, fonction, statut), chaîne vérifiée (`parentHash`) ; l'historique est dans la blockchain, pas dans une base |
| 3 | Cocher **Simuler une fraude** → rejouer | alertes IA ; `reportFraud` écrit les alertes dans le contrat |
| 4 | Section **MetaMask** : connecter, acheter avec Beta | MetaMask demande la confirmation ; le bloc apparaît dans l'explorateur |
| 5 | Acheter au-delà du quota / sans surplus | refus : MetaMask, terminal Hardhat (revert) et explorateur « ✗ annulée » |
| 6 | Remix : *At Address* avec l'adresse du contrat | `getTradeCount`, `trades(i)`, `tokenBalanceOf` = mêmes valeurs que le dashboard |
| 7 | Remix : `buyEnergy` | confirmation MetaMask, nouveau bloc visible dans l'explorateur |
| 8 | Section **Historique local SHA-256** : falsifier un échange | version pédagogique : la chaîne devient invalide |
| 9 | Terminal : `python tests/test_smartgrid.py` | 17 tests OK (dont le réseau réel) |
| 10 | Parcours du code | `EnergyP2P.sol`, `chain.py`, `simulation.py` (`step`), `ai_forecast.py` |

Question probable : « et Sepolia ? » → même contrat déployable via Remix + MetaMask sur Sepolia ; Hardhat choisi pour la fiabilité en démo (voir README §13).
