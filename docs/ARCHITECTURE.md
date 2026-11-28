# Architecture du code

Ce document explique **comment le code est organisé et pourquoi** (voir le [README](../README.md) pour la vue d'ensemble).

## 1. Flux de données

```
solar.py ──► Weather ─────────────┐
   │                              ▼
   └─► pv_output_per_kwp ──► Household.production_kw ──► SmartGrid.step()
                                                           │  1. production réelle / déclarée (fraude éventuelle)
ai_forecast.SolarForecaster ───── prévision ───────────────┤  2. contrôle IA → production validée
                                                           │  3. surplus / besoin par foyer
                                                           │  4. appariement au prorata
ledger (PythonLedger | Web3Ledger) ◄── buyEnergy ──────────┤  5. exécution par le contrat
Blockchain ◄── bloc « échange » ou « anomalie » ───────────┘  6. historique chaîné
```

## 2. Modules

### `smartgrid/solar.py`
- `clear_sky(hour)` : cloche centrée sur 13h. `ambient_temp(hour)` : température de la journée.
- `pv_output_per_kwp(hour, cloud, temp, noise)` : kW produits par kWc = ciel clair × (1 − 0,75·nuages) × (1 − 0,004·(T − 25)) × bruit.
- `Weather` : nuages en processus autorégressif (0,85·nuage + 0,15·U + N(0, 0,05)), `new_day()`, `sample(hour)`.

### `smartgrid/ai_forecast.py`
- `generate_dataset` : 300 jours synthétiques.
- `SolarForecaster` : entraîne le modèle retenu (Random Forest, ou `HourlyRegression` si scikit-learn est indisponible), calcule les métriques de 3 modèles de comparaison sur 60 jours jamais vus, puis le **seuil de fraude** `max(3σ, 0,04)`.
- `predict(hour, cloud, temp)` : kW par kWc.

### `smartgrid/ledger.py`
Interface commune : `register`, `declare_surplus`, `buy`, `tokens`, `get_trades`, `reset_day`.
- `PythonLedger` : mêmes règles que le contrat, mêmes messages d'erreur (`LedgerError`).
- `Web3Ledger` : compile `contracts/EnergyP2P.sol` (py-solc-x, EVM « paris ») et l'exécute sur EthereumTester.
- `make_ledger(prefer_web3)` : renvoie le vrai contrat si possible, sinon `PythonLedger`.

### `smartgrid/simulation.py`
- `Blockchain` : blocs `{index, timestamp, data, previous_hash, hash}`, `add_transaction`, `is_valid`.
- `Household` : panneaux (kWc), consommation de base, véhicule électrique, soldes.
- `SmartGrid.step()` : un pas de 30 min (voir flux ci-dessus). `run_day()` : tous les pas puis `resetDay`.

### `smartgrid/webapi.py` et `scripts/serve_dashboard.py`
`Session` pilote une `SmartGrid` (reset, step, day, tamper) et publie son état en JSON. `serve_dashboard.py` est un serveur `http.server` (bibliothèque standard) qui sert `web/` et expose `/api/*`. Le dashboard HTML n'affiche que ce JSON ; sans serveur il retombe sur sa simulation JavaScript autonome (valeurs exactes différentes).

### `smartgrid/experiments.py`
`run_scenarios(forecaster)` : 4 scénarios (avec/sans fraude × avec/sans IA), mêmes graines pour comparer proprement.

## 3. Choix de conception (et leurs raisons)

| Choix | Raison |
|---|---|
| Énergie en **Wh** entiers, jetons en **milli-jetons** (`TOKEN_SCALE = 1000`) | Solidity n'a pas de décimales ; sinon 20 Wh × 15 / 1000 = 0 jeton (échange gratuit). Un test le garantit. |
| Appariement **au prorata** | Un appariement « dans l'ordre » donnait un avantage au premier vendeur ; le prorata est équitable et rend la fraude visible. |
| Séparation train/test **par jours** | Évite la fuite d'information entre pas d'une même journée ; on teste sur des jours jamais vus. |
| `PythonLedger` + `Web3Ledger` | Tests rapides et sans dépendance lourde ; le vrai contrat reste exécutable si web3 est installé. |
| Repli de l'IA sans scikit-learn | Certaines machines (Windows Smart App Control) bloquent des DLL ; le projet doit rester utilisable. |
| Stocker une **copie** (`dict(trade)`) dans le bloc | Évite qu'une modification ultérieure du dictionnaire change le hash sans qu'on s'en aperçoive. |
| Serveur web en bibliothèque standard + dashboard HTML | Le dashboard affiche les vraies données du code Python, sans Streamlit ni pandas (que Windows peut bloquer). Mode autonome JavaScript gardé en secours. |

## 4. Ordre des contrôles dans `buyEnergy`
1. vendeur inscrit → 2. acheteur ≠ vendeur → 3. quantité > 0 → 4. énergie déclarée suffisante → 5. quota journalier → 6. jetons suffisants → 7. transfert + événement + ajout à `trades[]`.

## 5. Ce qui n'est PAS implémenté (volontairement)
Consensus multi-nœuds, signatures cryptographiques des compteurs, prix dynamique, réseau public. Voir « Limites » du README.

## 6. Couche blockchain (réseau Hardhat)

```
Remix ⇄ MetaMask ⇄ nœud Hardhat (chainId 31337) ⇄ smartgrid/chain.py ⇄ dashboard
```

- `contracts/EnergyP2P.sol` est compilé par Hardhat ; Python lit l'ABI et le bytecode dans `blockchain/artifacts/`.
- `smartgrid/chain.py` (`ChainLedger`) déploie le contrat et envoie chaque opération (`registerHousehold`, `declareSurplus`, `buyEnergy`, `reportFraud`, `resetDay`) par JSON-RPC. Bibliothèque standard uniquement : Keccak-256, encodage ABI et EIP-55 sont codés dans le module.
- **L'historique n'est pas dans une base de données** : `trades[]`, `alerts[]` et les blocs du nœud font foi. Le dashboard lit la chaîne (`/api/chain`, `/api/chain/lookup`) et vérifie le chaînage des `parentHash`.
- Le gas est fixé explicitement pour que les refus soient minés (transaction « annulée ») et visibles dans l'explorateur.
- MetaMask : le serveur fournit l'appel encodé (`/api/calldata`), MetaMask signe et envoie (`eth_sendTransaction`).
- `make_ledger()` retombe sur `PythonLedger` si aucun nœud ne répond.
- Limites : un seul nœud local, pas de testnet public à ce jour (Sepolia possible sans changer le contrat).
