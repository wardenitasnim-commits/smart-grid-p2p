# ☀️ Smart Grid P2P : partage d'énergie solaire entre foyers

> **Mini-projet IASER, Proposition 2.** Des foyers équipés de panneaux solaires s'échangent leur surplus d'électricité
> **automatiquement**, grâce à un **smart contract**, avec un historique **infalsifiable** (blockchain) et une **IA** qui
> prévoit la production et détecte les compteurs frauduleux.

[![tests](../../actions/workflows/tests.yml/badge.svg)](../../actions)

**Auteurs :** Tasnim Wardeni et Nada Mahjoub (binôme), filière MPIASER, 2026

**Lancement rapide (version complète avec blockchain) :** 2 terminaux : `npx hardhat node` (réseau), `python scripts/serve_dashboard.py` (dashboard), puis http://localhost:8000. Détails en [section 10](#10-installation-et-lancement). Sans Node.js, le dashboard fonctionne quand même en mode local.

**Ce que le projet démontre :** (1) un smart contract Solidity ; (2) un réseau Ethereum local (Hardhat) qui stocke **tout l'historique** (aucune base de données) ; (3) MetaMask et Remix reliés au même contrat ; (4) un explorateur de blocs dans le dashboard ; (5) le même contrat déployé sur le testnet public **Sepolia** ([§6.9](#69-déploiement-du-même-contrat-sur-sepolia-réseau-de-test-public)).

![Dashboard](docs/images/dashboard_fraude_ia.png)

| Réseau Hardhat + explorateur | MetaMask : achat signé | Remix : même contrat |
|---|---|---|
| ![](docs/images/chain_explorer_blocs.png) | ![](docs/images/chain_metamask_achat.png) | ![](docs/images/remix_contrat_charge.png) |

---

## Sommaire

1. [Le projet en bref](#1-le-projet-en-bref)
2. [Correspondance avec le cahier des charges](#2-correspondance-avec-le-cahier-des-charges)
3. [Fonctionnement de A à Z](#3-fonctionnement-de-a-à-z)
4. [Architecture](#4-architecture)
5. [Le smart contract](#5-le-smart-contract-contractsenergyp2psol)
6. [Réseau blockchain : Hardhat, MetaMask, Remix, explorateur](#6-réseau-blockchain--hardhat-metamask-remix-et-explorateur)
7. [Historique local SHA-256](#7-historique-local-sha-256-version-pédagogique)
8. [L'intelligence artificielle](#8-lintelligence-artificielle)
9. [Interfaces](#9-interfaces)
10. [Installation et lancement](#10-installation-et-lancement)
11. [Tests](#11-tests)
12. [Résultats](#12-résultats)
13. [Limites et perspectives (dont Sepolia)](#13-limites-et-perspectives)
14. [Glossaire](#14-glossaire)
15. [Auteurs et outils](#15-auteurs-et-outils)

---

## 1. Le projet en bref

**Problème.** Un foyer qui produit plus d'électricité solaire qu'il n'en consomme revend aujourd'hui son surplus au réseau,
à bas prix. Son voisin, lui, achète au prix fort. Un échange direct entre voisins est plus avantageux pour les deux.

**Solution simulée.** Quatre foyers virtuels, des compteurs intelligents simulés (type Linky), et une plateforme qui :

1. mesure toutes les 30 minutes la production et la consommation de chaque foyer ;
2. repère qui a un **surplus** et qui a un **besoin** ;
3. fait exécuter l'échange par un **smart contract** (vérifie solde, quota, transfère les jetons) ;
4. inscrit chaque échange dans une **vraie blockchain Ethereum locale** (réseau Hardhat, transactions visibles dans un explorateur, signables avec MetaMask, pilotables depuis Remix) ;
5. fait contrôler les mesures par une **IA** : si un compteur déclare bien plus que ce que la météo permet, la mesure est bloquée.

| Foyer | Panneaux | Particularité |
|---|---|---|
| Maison Alpha | 6 kWc | grosse production |
| Maison Beta | 4 kWc | véhicule électrique (recharge 3,7 kW de 12h à 16h) |
| Appartement Gamma | 0 kWc | pur consommateur |
| Maison Delta | 5 kWc | peut tricher (scénario de fraude) |

Paramètres : de 6h à 20h par pas de 30 min, prix 15 jetons/kWh, 1000 jetons par foyer au départ.

**L'historique est dans la blockchain, pas dans une base de données** : chaque échange et chaque alerte de fraude sont des transactions du smart contract.

> ⚠️ Les compteurs et la météo sont **simulés**, et le réseau principal est un nœud Ethereum **local** (Hardhat) ; le même contrat est aussi déployé sur le testnet public **Sepolia** (§6.9). Voir [Limites](#13-limites-et-perspectives).

---

## 2. Correspondance avec le cahier des charges

| Exigence de la proposition | Où c'est réalisé | Comment le vérifier |
|---|---|---|
| Compteurs Linky simulés pour 3-4 foyers | `smartgrid/solar.py`, `smartgrid/simulation.py` (classe `Household`) | `python scripts/demo_console.py` |
| Tableau de bord temps réel | `web/dashboard.html` (HTML/JS) alimenté par `scripts/serve_dashboard.py` (Python) ; `app.py` (Streamlit) en option | lancer le serveur, **Lecture automatique** |
| Smart contract : échange si surplus + besoin | `contracts/EnergyP2P.sol` (`declareSurplus`, `buyEnergy`) | Remix, ou `smartgrid/ledger.py` |
| Soldes, quotas, transferts de jetons | `EnergyP2P.sol` (`dailyQuotaWh`, `soldTodayWh`, tokens) | test `test_quota_journalier_respecte` |
| Historique immuable des transactions | **blockchain Ethereum locale (Hardhat)** : `trades[]`, `alerts[]` et blocs ; version pédagogique SHA-256 dans `simulation.py` | explorateur du dashboard, Remix `trades(i)` |
| Wallet / MetaMask | section « MetaMask » du dashboard (connexion, signature des achats) | [§6.5](#65-acheter-avec-metamask-depuis-le-dashboard) |
| Remix IDE relié au réseau | *Browser Extension → MetaMask* + *At Address* | [§6.7](#67-remix-pilote-le-même-contrat) |
| Réseau P2P + explorateur de blocs | Hardhat (chainId 31337) + section « Explorateur » | [§6.4](#64-le-dashboard-communique-avec-le-réseau) |
| Back-end Python | package `smartgrid/` | `python tests/test_smartgrid.py` |
| Solidity | `contracts/EnergyP2P.sol` (compilable dans Remix) | voir section 5 |
| Interface web simple (HTML/JS ou Streamlit) | `web/dashboard.html` + serveur Python `scripts/serve_dashboard.py` (et `app.py`) | section 9 |
| *Bonus* : IA (prévision, détection de fraude) | `smartgrid/ai_forecast.py` | `python scripts/demo_console.py --fraud` |

---

## 3. Fonctionnement de A à Z

À chaque pas de 30 minutes, la classe `SmartGrid` exécute `step()` :

```mermaid
sequenceDiagram
    autonumber
    participant M as Météo + compteurs simulés
    participant IA as IA (prévision)
    participant G as SmartGrid (appariement)
    participant C as Smart contract
    participant B as Blockchain
    M->>G: production et consommation de chaque foyer
    G->>IA: production déclarée vs production prévue ?
    IA-->>G: mesure suspecte (bloquée) ou normale
    G->>B: bloc « alerte fraude » si suspecte
    G->>G: surplus = prod - conso, besoin = conso - prod
    G->>G: répartition au prorata des besoins sur les surplus
    loop pour chaque échange
        G->>C: buyEnergy(vendeur, Wh, prix)
        C-->>G: OK (jetons transférés) ou refus (quota, solde...)
        G->>B: bloc « échange » (hash du bloc précédent inclus)
    end
```

**Étape par étape :**

1. **Météo** : couverture nuageuse (processus autorégressif) et température évoluent au cours de la journée.
2. **Production** : courbe en cloche centrée sur 13h × (1 − 0,75·nuages) × (1 − 0,004·(T − 25)) × bruit, multipliée par les kWc du foyer.
3. **Consommation** : profil horaire par foyer (pic du matin vers 8h, pic du soir vers 20h, recharge du véhicule électrique de Beta de 12h à 16h).
4. **Contrôle IA** : la production déclarée est comparée à la prévision. Si elle la dépasse de plus que le seuil, elle est ramenée à la prévision et une alerte est écrite dans la blockchain.
5. **Appariement** : les besoins des acheteurs sont servis **au prorata** à partir des surplus des vendeurs.
6. **Contrat (sur la blockchain Hardhat)** : chaque appel est une transaction ; pour chaque paire, `buyEnergy` vérifie (dans cet ordre) vendeur inscrit, pas d'auto-achat, quantité > 0, énergie disponible, **quota journalier**, jetons suffisants. Sinon l'échange est **refusé**.
7. **Blockchain** : la transaction est minée dans un bloc Ethereum (qui référence le hash du bloc précédent). Un refus est miné aussi, marqué « annulée ». En parallèle, une copie pédagogique SHA-256 est tenue localement (§7).
8. **Affichage** : le dashboard montre soldes, courbes, échanges, alertes, validité de la chaîne.

---

## 4. Architecture

### 4.1 Vue d'ensemble : du navigateur à la blockchain

Voir le schéma détaillé en [§6.1](#61-architecture). Le code Python parle au réseau par JSON-RPC (`smartgrid/chain.py`).

### 4.2 Modules Python

```mermaid
flowchart LR
    subgraph Données
      S[solar.py<br/>météo + production]
    end
    subgraph Cœur
      SIM[simulation.py<br/>Household, Blockchain, SmartGrid]
      L[ledger.py<br/>PythonLedger / Web3Ledger]
      CH[chain.py<br/>ChainLedger : JSON-RPC]
      AI[ai_forecast.py<br/>SolarForecaster]
    end
    SC[(contracts/EnergyP2P.sol)]
    subgraph Interfaces
      API[webapi.py + serve_dashboard.py<br/>API JSON]
      D[web/dashboard.html]
      ST[app.py Streamlit]
      CO[scripts/demo_console.py]
      NB[notebooks/*.ipynb]
    end
    S --> SIM
    S --> AI
    AI --> SIM
    L --> SIM
    SC -. compilé par .-> L
    CH --> L
    CH <--> HH[(Nœud Hardhat)]
    SC -. déployé sur .-> HH
    SIM --> API
    API --> D
    SIM --> ST
    SIM --> CO
    SIM --> NB
```

```
smart-grid-p2p/
├── contracts/EnergyP2P.sol        # smart contract Solidity
├── hardhat.config.js, package.json # réseau Hardhat (Node.js)
├── blockchain/                    # artefacts compilés (ABI, bytecode) + notes
├── smartgrid/                     # package Python (le cœur)
│   ├── solar.py                   #   météo + modèle physique de production
│   ├── ai_forecast.py             #   IA : prévision + seuil de fraude
│   ├── ledger.py                  #   pont vers le contrat (Python, web3 ou chaîne)
│   ├── chain.py                   #   client JSON-RPC, Keccak, ABI, explorateur (stdlib)
│   ├── simulation.py              #   foyers, blockchain, appariement
│   ├── webapi.py                  #   API JSON qui publie la simulation Python
│   └── experiments.py             #   4 scénarios comparés
├── web/dashboard.html             # interface HTML/JS (affiche les données du serveur Python, ou mode autonome)
├── app.py                         # interface Streamlit
├── scripts/
│   ├── demo_console.py            #   démo temps réel en terminal
│   ├── chain_demo.py              #   démo console sur le réseau Hardhat
│   ├── serve_dashboard.py         #   serveur web local (bibliothèque standard)
│   └── generate_report.py         #   figures + docs/resultats.html
├── tests/test_smartgrid.py        # 17 tests automatiques
├── tests/mock_node.py             # faux nœud JSON-RPC pour les tests
├── notebooks/                     # version Colab pas à pas
├── docs/                          # ARCHITECTURE, images, résultats, sorties
└── .github/workflows/tests.yml    # tests automatiques à chaque push
```

| Module | Rôle | Classes / fonctions clés |
|---|---|---|
| `solar.py` | Génère météo et production | `Weather`, `pv_output_per_kwp` |
| `ai_forecast.py` | Entraîne et utilise l'IA | `SolarForecaster`, `HourlyRegression` |
| `ledger.py` | Exécute les règles du contrat | `PythonLedger`, `Web3Ledger`, `make_ledger` |
| `chain.py` | Envoie les transactions au nœud, lit blocs et événements | `ChainLedger`, `Rpc`, `keccak256`, `encode_call` |
| `simulation.py` | Orchestre la simulation | `Household`, `Blockchain`, `SmartGrid` |
| `webapi.py` | Publie la simulation Python en JSON pour le dashboard | `Session` |
| `experiments.py` | Compare avec/sans fraude, avec/sans IA | `run_scenarios` |

Détails et choix de conception : [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

---

## 5. Le smart contract (`contracts/EnergyP2P.sol`)

Solidity `^0.8.20` (compilé en 0.8.24 par Hardhat). Il stocke pour chaque foyer : nom, jetons, énergie disponible, quota journalier, énergie déjà vendue.

| Fonction | Rôle |
|---|---|
| `registerHousehold(account, name, initialTokens, quotaWh)` | inscrit un foyer |
| `setQuota(account, quotaWh)` | change le quota journalier |
| `declareSurplus(Wh)` | le vendeur déclare de l'énergie disponible |
| `buyEnergy(seller, energyWh, pricePerKwh)` | l'acheteur achète : contrôles puis transfert de jetons |
| `resetDay()` | remet les compteurs de quota à zéro |
| `remainingQuotaWh(seller)` | quota restant |
| `reportFraud(account, reportedWh, validatedWh)` | enregistre une alerte de fraude dans `alerts[]` (événement `FraudDetected`) |
| `tokenBalanceOf(account)` / `energyBalanceOf(account)` | soldes de jetons et d'énergie |
| `getAlertCount()` / `getTradeCount()` | tailles de l'historique |

Chaque échange émet un événement et est ajouté au tableau `trades[]`, chaque fraude à `alerts[]` : **l'historique est on-chain**.
Le prix total est `Wh × prix / 1000` ; Solidity n'a pas de décimales, d'où le choix d'unités entières (Wh).

**Trois implémentations des mêmes règles, dans `ledger.py` et `chain.py` :**

- `ChainLedger` : **le vrai contrat** exécuté sur le réseau Hardhat (utilisé si un nœud répond) ;
- `PythonLedger` : règles réimplémentées en Python, repli automatique sans nœud ;
- `Web3Ledger` : compile et exécute le **vrai** `.sol` sur une blockchain locale (`eth-tester`), si `web3` est installé.

> Le contrat a été compilé, déployé et testé dans **Remix IDE** (VM Prague, compilateur 0.8.39) : inscription, achat, refus pour quota dépassé (`Quota journalier depasse`), voir ci-dessous.
> Le chemin `Web3Ledger` n'a pas été exécuté dans l'environnement de développement (voir [Limites](#13-limites-et-perspectives)).

**Premiers tests dans Remix (environnement Remix VM, avant le réseau Hardhat)** (https://remix.ethereum.org, environnement *Remix VM* Prague, compilateur 0.8.39).
Le compte 1 déploie le contrat (propriétaire) et inscrit deux foyers avec `registerHousehold` : Alpha (vendeur, compte 2) et Beta (acheteur, compte 3).
Alpha déclare un surplus de 20 000 Wh avec `declareSurplus`, et son quota journalier est de 10 000 Wh.

| Appel | Résultat observé |
|---|---|
| `registerHousehold` pour Alpha et pour Beta (1000 jetons chacun) | `households(adresse)` renvoie `registered true`, `tokenBalance 1000` ; `getHouseholdCount` = 2 |
| `declareSurplus(20000)` depuis Alpha | `energyBalance 20000` |
| `buyEnergy(Alpha, 2000, 15)` depuis Beta | **accepté** : 2000 × 15 / 1000 = 30 jetons ; Alpha `tokenBalance 1030` et `energyBalance 18000`, Beta `tokenBalance 970` ; `trades(0)` enregistre l'échange (`totalPrice 30`) ; `getTradeCount` = 1 |
| `remainingQuotaWh(Alpha)` | 8000 (10 000 − 2000 déjà vendus) |
| `buyEnergy(Alpha, 9000, 15)` depuis Beta | **refusé** : `Quota journalier depasse` (2000 + 9000 > 10 000), aucun jeton ne bouge |
| `buyEnergy` où l'acheteur et le vendeur sont le même compte | **refusé** : `Auto-achat interdit` |
| `buyEnergy` auprès d'un vendeur qui n'a rien déclaré | **refusé** : `Surplus insuffisant` |

Compilation du contrat :

![Compilation dans Remix](docs/images/remix_compilation.png)

Achat accepté, soldes et échange enregistré dans `trades` :

![Achat accepté](docs/images/remix_achat_ok.png)

Achat refusé pour dépassement de quota :

![Achat refusé : quota dépassé](docs/images/remix_quota_refuse.png)

Historique des transactions (succès en vert, refus en rouge) :

![Historique des transactions](docs/images/remix_historique.png)

---

## 6. Réseau blockchain : Hardhat, MetaMask, Remix et explorateur

C'est la partie qui répond à l'architecture demandée : **smart contract + Remix ↔ wallet (MetaMask) ↔ réseau P2P ↔ explorateur de blocs**.
**L'historique des échanges n'est pas stocké dans une base de données : il est écrit dans une blockchain Ethereum** (nœud Hardhat local).
Le serveur Python ne garde aucune table d'échanges ; il lit la chaîne.

### 6.1 Architecture

```mermaid
flowchart TB
    subgraph Outils["Outils de l'utilisateur"]
      RX["Remix IDE<br/>(écrire, compiler, appeler le contrat)"]
      MM["MetaMask<br/>(wallet : clés, signature)"]
      DB["Dashboard web<br/>(simulation + explorateur + bouton MetaMask)"]
    end
    subgraph Net["Réseau Ethereum local : Hardhat, chainId 31337, http://127.0.0.1:8545"]
      N["Nœud Hardhat<br/>20 comptes, 10 000 ETH de test"]
      SC[("Smart contract EnergyP2P<br/>soldes, quotas, trades[], alerts[]")]
      BL["Blocs et transactions<br/>= historique infalsifiable"]
      N --- SC
      N --- BL
    end
    PY["Serveur Python<br/>smartgrid/chain.py (JSON-RPC)"]
    RX <-->|"Injected Provider - MetaMask"| MM
    MM <-->|"signe et envoie les transactions"| N
    DB <-->|"window.ethereum"| MM
    DB <-->|"API JSON"| PY
    PY <-->|"JSON-RPC : eth_sendTransaction, eth_call, eth_getBlockByNumber"| N
```

*(Version image du schéma : [`docs/images/architecture_reseau.png`](docs/images/architecture_reseau.png).)*

Correspondance avec le schéma demandé :

| Élément du schéma | Dans le projet |
|---|---|
| Smart contract | `contracts/EnergyP2P.sol` (Solidity 0.8.24), compilé par Hardhat |
| Remix IDE | Remix se connecte via MetaMask au même réseau et pilote **le même contrat** (*At Address*) |
| Wallet / MetaMask | extension MetaMask, réseau « Hardhat Localhost », comptes de test importés |
| Réseau P2P (Sepolia / **Hardhat** / Ganache) | **Hardhat** (nœud local, utilisé par le dashboard) **et Sepolia** (même contrat déployé sur un testnet public, voir [§6.9](#69-déploiement-du-même-contrat-sur-sepolia-réseau-de-test-public)) |
| Explorateur de blockchain | section « Explorateur » du dashboard (blocs, transactions, recherche, vérification des hash) |
| Historique stocké en blockchain | tableaux `trades[]` et `alerts[]` du contrat + blocs du nœud ; aucune base de données |

### 6.2 Ce qui est écrit dans la blockchain

Chaque action du simulateur est une **vraie transaction signée** dans un bloc, pas un simple calcul Python :

| Événement de la simulation | Transaction sur la chaîne |
|---|---|
| Inscription d'un foyer | `registerHousehold` |
| Surplus solaire déclaré | `declareSurplus` |
| Échange entre deux foyers | `buyEnergy` → ajoute une entrée dans `trades[]` + événement |
| Mesure frauduleuse détectée par l'IA | `reportFraud` → ajoute une entrée dans `alerts[]` + événement `FraudDetected` |
| Nouvelle journée | `resetDay` |
| Échange refusé (quota, surplus, solde…) | transaction **annulée** (revert) : elle reste visible dans l'explorateur avec son gas |

Le gas est fixé explicitement par `chain.py`, ce qui fait que même un refus est **miné** et donc visible.

### 6.3 Comment Python parle à la blockchain (`smartgrid/chain.py`)

Aucune bibliothèque externe : uniquement la bibliothèque standard de Python.

- **JSON-RPC** (`urllib`) vers `http://127.0.0.1:8545` : `eth_sendTransaction`, `eth_call`, `eth_getBlockByNumber`, `eth_getTransactionReceipt`…
- **Keccak-256** réimplémenté en Python pour calculer les sélecteurs de fonctions (vérifié sur des vecteurs de test connus) ;
- **Encodage ABI** manuel des arguments et décodage des réponses ; adresses au format **EIP-55** ;
- les **raisons de refus** du contrat (`Quota journalier depasse`, `Surplus insuffisant`…) sont relues dans la réponse du nœud ;
- si aucun nœud ne répond, `make_ledger()` **retombe automatiquement** sur le `PythonLedger` : le projet reste utilisable sans Node.

Le contrat est déployé **depuis Python** à chaque remise à zéro du dashboard (ABI et bytecode lus dans `blockchain/artifacts/`).
Le dashboard indique alors « blockchain : réseau Hardhat » ; sans nœud, il indique le mode local.

Comptes utilisés (clés de test publiques de Hardhat, **sans aucune valeur réelle**) :

| Compte | Rôle | Adresse |
|---|---|---|
| #0 | propriétaire du contrat | `0xf39F…2266` |
| #1 | Maison Alpha | `0x70997970C51812dc3A010C7d01b50e0d17dc79C8` |
| #2 | Maison Beta | `0x3C44CdDdB6a900fa2b585dd299e03d12FA4293BC` |
| #3 / #4 | Appartement Gamma / Maison Delta | comptes Hardhat suivants |

### 6.4 Le dashboard communique avec le réseau

Barre de réseau (Remix ⇄ MetaMask ⇄ Hardhat ⇄ Python), avec adresse du contrat, numéro de bloc et chaîne :

![Barre réseau du dashboard](docs/images/chain_dashboard_reseau.png)

**Explorateur de blocs.** Blocs récents, transactions (de, fonction appelée, statut), échanges et alertes lus **dans le contrat**, champ de recherche (hash, numéro de bloc, adresse) et bandeau de vérification : le dashboard contrôle que chaque bloc référence bien le hash du précédent (`parentHash`).

![Explorateur : blocs](docs/images/chain_explorer_blocs.png)

![Les échanges lus sur la chaîne](docs/images/chain_echanges_on_chain.png)

### 6.5 Acheter avec MetaMask depuis le dashboard

Le bouton « Connecter MetaMask » ajoute/active le réseau Hardhat Localhost (chainId 31337). Pour un achat, le serveur encode l'appel (`/api/calldata`), **MetaMask demande la confirmation et signe**, puis la transaction est minée et apparaît dans l'explorateur.

![Achat confirmé avec MetaMask](docs/images/chain_metamask_achat.png)

![Transaction dans l'explorateur (bloc 459)](docs/images/chain_explorer_achat_ok.png)

### 6.6 Les refus du contrat sont visibles partout

Un achat qui viole une règle du contrat **n'est pas exécuté** : MetaMask affiche l'erreur, le terminal Hardhat affiche le *revert*, et l'explorateur montre la transaction « ✗ annulée » (blocs 460 à 462).

| MetaMask : quota dépassé | MetaMask : surplus insuffisant |
|---|---|
| ![](docs/images/chain_refus_quota_metamask.png) | ![](docs/images/chain_refus_surplus_metamask.png) |

![Terminal Hardhat : revert](docs/images/chain_refus_quota_terminal_hardhat.png)

![Trois transactions annulées dans l'explorateur](docs/images/chain_explorer_3_refus.png)

L'ordre des contrôles se lit dans le gas consommé : 29 628 pour un refus « surplus » (vérifié tôt) contre 34 210 pour un refus « quota » (vérifié plus loin).

### 6.7 Remix pilote le même contrat

Remix (https://remix.ethereum.org) : *Deploy & run* → Environment **Browser Extension → MetaMask** (réseau Hardhat Localhost), puis **+ Add Contract / At Address** avec l'adresse affichée par le dashboard. Remix lit et écrit alors **le contrat déjà déployé par Python** ; Remix affiche « GoChain Testnet » et la devise « GO » pour le chainId 31337, c'est cosmétique.

| Remix connecté à Hardhat | Contrat chargé *At Address* |
|---|---|
| ![](docs/images/remix_hardhat_connecte.png) | ![](docs/images/remix_contrat_charge.png) |

| `trades(62)` : l'échange lu dans la chaîne | `tokenBalanceOf` de Beta : 856720 |
|---|---|
| ![](docs/images/remix_trades_62.png) | ![](docs/images/remix_solde_beta.png) |

Achat `buyEnergy` lancé **depuis Remix**, confirmé dans MetaMask, puis visible dans l'explorateur du dashboard (bloc 463) :

| Confirmation MetaMask depuis Remix | `getTradeCount` passe à 64 | Bloc 463 dans l'explorateur |
|---|---|---|
| ![](docs/images/remix_achat_metamask.png) | ![](docs/images/remix_get_trade_count.png) | ![](docs/images/chain_explorer_apres_remix.png) |

### 6.8 Test réel, résumé

| Étape | Résultat observé |
|---|---|
| Journée simulée avec fraude (Delta ×2, 11h-14h) | 62 échanges et 7 alertes inscrits sur la chaîne |
| Achat de Beta via MetaMask | bloc 459, échange n° 62, 15 jetons, solde Beta 856,72 |
| Trois achats invalides | blocs 460 à 462 annulés, raisons lues dans MetaMask et dans Hardhat |
| Remix : `getTradeCount` | 63, puis `trades(62)` et `tokenBalanceOf` cohérents avec le dashboard |
| Remix : `buyEnergy` de 500 Wh | bloc 463, `getTradeCount` = 64, visible dans l'explorateur |

### 6.9 Déploiement du même contrat sur Sepolia (réseau de test public)

Le contrat `EnergyP2P.sol` a aussi été déployé sur **Sepolia** (réseau de test public d'Ethereum, chain ID 11155111) avec Remix et MetaMask, le 30 novembre 2026. Le code du contrat n'a **pas été modifié** par rapport à la version testée sur Hardhat.

| Élément | Valeur |
|---|---|
| Contrat | [`0x5702717F607Fd22C87190fE63522b2077663DF30`](https://sepolia.etherscan.io/address/0x5702717F607Fd22C87190fE63522b2077663DF30) |
| Alpha (vendeur, compte 1) | `0xf86C96fe325b429c1490Ba221218a4d3966FA5f8` |
| Beta (acheteur, compte 2) | `0x86DBbA5dE3dB29Cd2d4dfe2fcdE488CdB5E735CB` |
| Transaction d'achat (`buyEnergy`) | [`0x67932b4f…e374d16d`](https://sepolia.etherscan.io/tx/0x67932b4fccb079e00e2fde28243f5c6514f25188cbeca070b0634e7be374d16d) (statut Success, bloc 12245383) |

**Étapes réalisées**

1. Ajout du réseau Sepolia à MetaMask et obtention d'ETH de test gratuits (faucet à minage).
2. Déploiement depuis Remix (*Environment* : Browser Extension → MetaMask, réseau Sepolia).
3. `registerHousehold` pour Alpha et Beta (1000 jetons, quota 10 000 Wh).
4. `declareSurplus(20000)` par Alpha.
5. `buyEnergy(Alpha, 2000, 15)` par Beta : 2 kWh à 15 jetons/kWh, soit 30 jetons.
6. Vérification avec `trades(0)` : vendeur Alpha, acheteur Beta, 2000 Wh, prix unitaire 15, prix total 30.

**Preuves (captures)**

| 1. MetaMask : déploiement sur Sepolia | 2. Remix : contrat déployé (badge Sepolia) | 3. Remix : les 5 transactions |
|---|---|---|
| ![](docs/sepolia/01-metamask-deploiement.png) | ![](docs/sepolia/02-remix-contrat-sepolia.png) | ![](docs/sepolia/03-remix-transactions.png) |

`trades(0)` lit directement l'état du contrat sur Sepolia :

![trades(0) dans Remix](docs/sepolia/04-remix-trades-0.png)

La transaction d'achat sur Etherscan (statut **Success**, bloc 12245383, envoyée par le compte de Beta), puis les appels reçus par le contrat (onglet *Internal Transactions*) :

![Transaction d'achat sur Etherscan](docs/sepolia/05-etherscan-achat.png)

![Appels internes vers le contrat sur Etherscan](docs/sepolia/06-etherscan-internal-txns.png)

**Remarques**

- Les ETH de Sepolia sont gratuits et sans valeur : ce déploiement n'a coûté aucun argent réel. Seuls des comptes créés par MetaMask ont été utilisés (jamais les clés publiques de Hardhat).
- MetaMask a fait passer l'appel par son module de délégation : sur Etherscan, l'appel au contrat apparaît dans l'onglet *Internal Txns* et non dans la liste *Transactions* du contrat.
- Le code source n'a pas été « vérifié » sur Etherscan ; l'état du contrat se lit avec `trades(0)` dans Remix.
- Le dashboard reste sur le réseau Hardhat local : il envoie des centaines de transactions, trop pour un testnet public. Sepolia sert à montrer que le même contrat fonctionne sur un réseau public.

---

## 7. Historique local SHA-256 (version pédagogique)

> Cette section décrit la chaîne **pédagogique** locale, conservée pour montrer le principe de falsification. La vraie blockchain du projet est celle de la [section 6](#6-réseau-blockchain--hardhat-metamask-remix-et-explorateur).

Classe `Blockchain` (`simulation.py`). Chaque bloc contient : index, horodatage, données, **hash du bloc précédent**, hash propre (SHA-256).

```
Bloc 0 (genèse) ◄── Bloc 1 ◄── Bloc 2 ◄── ...
hash0               prev=hash0   prev=hash1
```

`is_valid()` recalcule tous les hash : modifier un ancien bloc change son hash, donc casse le lien avec le suivant.
**Démo :** bouton « Falsifier un ancien échange » ou `python scripts/demo_console.py --tamper` → « NON ❌ la falsification est détectée ».

Ce n'est pas un réseau : c'est une chaîne de hash locale qui illustre le principe d'immuabilité. Sur la chaîne Hardhat, c'est le nœud qui garantit l'historique (chaque bloc référence le `parentHash` du précédent, et le dashboard le vérifie).

---

## 8. L'intelligence artificielle

### Prévision de la production
- **Données** : 300 jours simulés × 29 mesures (**synthétiques**, générées par `solar.py`).
- **Séparation par jours entiers** : 240 jours pour l'entraînement, 60 jours **jamais vus** pour le test (6 960 / 1 740 lignes).
- **Variables** : heure, nuages, température. Cible : kW produits par kWc.
- **Modèle retenu** : Random Forest (150 arbres). **Repli** automatique sur une régression par créneau horaire (numpy seul) si scikit-learn est absent ou bloqué.

| Modèle | MAE (kW/kWc) | RMSE | R² |
|---|---|---|---|
| Random Forest (retenu) | 0,0050 | 0,0082 | 0,9986 |
| Régression par créneau horaire | 0,0042 | 0,0063 | 0,9992 |
| Moyenne par heure (sans météo) | 0,0330 | 0,0519 | 0,9448 |
| Régression linéaire | 0,1770 | 0,2062 | 0,1296 |

**Interprétation.** Sur ces données synthétiques, la régression par créneau horaire est **légèrement meilleure** que la forêt
aléatoire, car la production simulée est quasi linéaire en (nuages, température) à heure fixée. Les deux dépassent largement
les modèles de référence. Les R² très élevés viennent du fait que les données sont générées par une formule : sur des mesures
réelles, ils seraient plus bas. Importance des variables (RF) : heure 94,6 %, nuages 5,3 %, température 0,1 %.

### Détection de fraude
Seuil = max(3 σ des erreurs, 0,04 kW/kWc), soit **0,04 kW/kWc**. Taux de faux positifs mesuré sur le jeu de test : **0,06 %**.
Si production déclarée > prévue + seuil → mesure suspecte, ramenée à la prévision, alerte inscrite dans la blockchain.

---

## 9. Interfaces

| Interface | Lancement | Source des données |
|---|---|---|
| **Dashboard web alimenté par Python** (recommandé) | `python scripts/serve_dashboard.py` puis http://localhost:8000 | **le code Python du projet** (`SmartGrid`, contrat, blockchain, IA) |
| `scripts/demo_console.py` | `python scripts/demo_console.py` | code Python, affichage dans le terminal |
| `web/dashboard.html` seul (mode autonome) | double-clic | copie de la logique en JavaScript, calculée dans le navigateur (aucune installation) |
| `app.py` (Streamlit) | `streamlit run app.py` | code Python (nécessite Streamlit et pandas) |
| `notebooks/Presentation_Simulation.ipynb` | Google Colab | code Python |

**Comment le dashboard est relié au code.** `scripts/serve_dashboard.py` démarre un petit serveur web avec la seule bibliothèque
standard de Python (donc rien à installer). Il garde en mémoire une `SmartGrid` et expose une API JSON
(`smartgrid/webapi.py`) : `/api/reset`, `/api/step`, `/api/day`, `/api/tamper`, `/api/state`, et pour la blockchain `/api/chain`, `/api/chain/lookup?q=`, `/api/calldata`. Chaque clic du navigateur appelle le
code Python (visible dans le terminal : `SmartGrid.step() à 11h00 : 17 échanges, 1 alertes IA...`), et la page n'affiche que le JSON reçu.
Le navigateur ne calcule donc rien dans ce mode. Un test (`test_api_web_reflete_la_simulation_python`) vérifie que les données
publiées sont identiques à celles de `SmartGrid`.

```mermaid
sequenceDiagram
    participant N as Navigateur (dashboard.html)
    participant S as serve_dashboard.py
    participant G as SmartGrid (Python)
    N->>S: GET /api/step
    S->>G: step()
    G-->>S: mesures, échanges, alertes, blocs
    S-->>N: JSON
    N->>N: affichage (graphiques, tables)
```

Si la page est ouverte directement (double-clic, sans serveur), elle détecte l'absence d'API et utilise sa simulation JavaScript
intégrée, qui reprend la même logique mais **pas les mêmes valeurs exactes** (générateur aléatoire différent).

![Dashboard alimenté par Python](docs/images/dashboard_python_fraude_ia.png)

| Journée sans fraude | Fraude détectée par l'IA |
|---|---|
| ![](docs/images/dashboard_journee_sans_fraude.png) | ![](docs/images/dashboard_detection_fraude.png) |

| Blockchain falsifiée | Quotas du contrat |
|---|---|
| ![](docs/images/dashboard_blockchain_falsifiee.png) | ![](docs/images/dashboard_quota_contrat.png) |

---

## 10. Installation et lancement

**Option A : dashboard seul, zéro installation.** Ouvrir `web/dashboard.html` dans Chrome, Edge ou Firefox (mode autonome, simulation JavaScript).

**Option B : Python seul (3.10+), sans blockchain réelle.**
```bash
git clone https://github.com/wardenitasnim-commits/smart-grid-p2p.git
cd smart-grid-p2p
python -m venv .venv
.venv\Scripts\Activate.ps1          # Windows PowerShell  (Linux/Mac : source .venv/bin/activate)
pip install -r requirements.txt
python tests/test_smartgrid.py      # 17 tests (le test du réseau réel est ignoré sans nœud)
python scripts/demo_console.py      # démo temps réel (terminal)
python scripts/serve_dashboard.py   # dashboard : http://localhost:8000 (mode local, sans nœud)
```
Seul `numpy` est indispensable : sans scikit-learn, l'IA bascule sur son repli.

**Option B+ : version complète avec la blockchain Hardhat (recommandée).** Prérequis : Node.js LTS (https://nodejs.org).

*Une seule fois :*
```powershell
Set-ExecutionPolicy -Scope Process Bypass     # Windows : autorise npm dans ce terminal
npm install                                   # installe Hardhat (dossier node_modules)
npx hardhat compile                           # compile le contrat -> blockchain/artifacts/
```

*À chaque démonstration, 2 terminaux (dans le dossier du projet) :*
```powershell
# Terminal A : le réseau blockchain (laisser ouvert)
npx hardhat node

# Terminal B : le dashboard (venv activé)
python scripts/serve_dashboard.py
```
Puis ouvrir http://localhost:8000 : la barre de réseau doit indiquer **Hardhat** et le dashboard déploie le contrat tout seul.
Console seule : `python scripts/chain_demo.py --fraud`.

**MetaMask** (extension depuis https://metamask.io ou le Chrome Web Store, éditeur Consensys) :
1. créer un portefeuille de test ; dans le dashboard, **Connecter MetaMask** : le réseau *Hardhat Localhost* (RPC `http://127.0.0.1:8545`, chainId `31337`, devise ETH) est ajouté ;
2. importer un compte : *Ajouter un compte → Clé privée* avec la clé publique de test du compte #2 (Maison Beta) affichée au démarrage de `npx hardhat node` ;
3. acheter depuis la section « MetaMask » du dashboard, puis confirmer dans MetaMask.

> ⚠️ Les clés de Hardhat sont **publiques** : à n'utiliser que sur ce réseau de test, **jamais** avec de vrais fonds.

**Remix :** https://remix.ethereum.org → *Deploy & run* → Environment **Browser Extension → MetaMask** → *Deployed Contracts* → **+ Add Contract** → coller l'adresse du contrat (affichée dans le dashboard) → *At Address*.

**Problèmes fréquents**

| Symptôme | Solution |
|---|---|
| `npm : ... l'exécution de scripts est désactivée` | `Set-ExecutionPolicy -Scope Process Bypass` dans chaque nouveau terminal |
| `npx hardhat` télécharge « Hardhat 3 » ou ne trouve pas de configuration | on n'est pas dans le dossier du projet (celui qui contient `hardhat.config.js`) |
| `No module named numpy` | activer le venv, puis `pip install numpy` |
| Dashboard en « mode local » | le nœud Hardhat n'est pas lancé : démarrer le terminal A puis cliquer sur Réinitialiser |
| MetaMask : « nonce too high » / transactions bloquées après un redémarrage du nœud | MetaMask → Paramètres → Avancé → **Effacer les données de l'onglet activité** |
| MetaMask : « request already pending » | répondre à la fenêtre MetaMask déjà ouverte, ne cliquer qu'une fois |
| Achat MetaMask « annulé » | le compte doit être un foyer inscrit (importer la clé du compte #2) ; message de refus visible dans MetaMask et le terminal Hardhat |

**Option C : Google Colab.** Ouvrir `notebooks/Presentation_Simulation.ipynb`, exécuter la première cellule (clone du dépôt).

**Option D : vrai contrat via web3 (facultatif, non utilisé par la démo).**
```bash
pip install web3 "eth-tester[py-evm]" py-solc-x     # internet requis (compilateur Solidity)
python scripts/demo_console.py --web3
```

---

## 11. Tests

`python tests/test_smartgrid.py` (ou `python -m pytest tests`) : **17 tests**, également lancés par GitHub Actions.

| Famille | Ce qui est vérifié |
|---|---|
| Simulation | énergie vendue = achetée ; jetons conservés (4 × 1000) |
| Blockchain | chaîne valide, puis invalide si un bloc est modifié |
| IA | bat les modèles de référence ; < 1 % de faux positifs ; fraude détectée et gain annulé ; repli sans scikit-learn |
| API web | les données publiées au dashboard sont identiques à celles de `SmartGrid` |
| Blockchain réelle | Keccak-256 et encodage ABI (vecteurs connus) ; `ChainLedger` identique à `PythonLedger` ; explorateur et alertes ; refus on-chain ; **test sur un vrai nœud Hardhat** (ignoré si aucun nœud ne tourne) |
| Contrat | chaque échange passe par le contrat ; quota respecté ; échanges invalides refusés ; aucun échange gratuit par arrondi ; vrai contrat Solidity (si web3 installé) |

Sortie d'une exécution (`docs/sorties/tests.txt`) :

```text
OK  test_conservation_energie_et_jetons
OK  test_chaine_valide_puis_altere
OK  test_ia_meilleure_que_les_baselines
OK  test_peu_de_faux_positifs
OK  test_fraude_detectee_et_neutralisee
OK  test_repli_sans_scikit_learn
OK  test_contrat_execute_les_echanges
OK  test_quota_journalier_respecte
OK  test_contrat_refuse_les_echanges_invalides
OK  test_pas_d_echange_gratuit
OK  test_api_web_reflete_la_simulation_python
    (ignoré : web3/solc indisponible : ModuleNotFoundError)
OK  test_web3_optionnel
OK  test_keccak_et_abi
OK  test_ledger_blockchain_identique_au_python
OK  test_explorateur_et_alertes_sur_la_chaine
OK  test_contrat_refuse_sur_la_chaine
OK  test_chain_hardhat_reel      (avec « npx hardhat node » lancé : exécuté sur le vrai réseau)
Tous les tests passent ✅  (17 tests)
```

---

## 12. Résultats

Quatre scénarios sur la même journée (graine 42) : gain de Maison Delta (jetons).

| Scénario | Jetons Delta | Énergie vendue (kWh) | Alertes IA |
|---|---|---|---|
| 1. Sans fraude, sans IA | 1072,18 | 4,81 | 0 |
| 2. Sans fraude, avec IA | 1072,18 | 4,81 | 0 |
| 3. **Fraude, sans IA** | **1087,86** (+15,68) | 5,86 | 0 |
| 4. **Fraude, avec IA** | **1072,32** (+0,14) | 4,82 | 7 |

*Ces quatre scénarios sont calculés par `smartgrid/experiments.py`, sans quota ni contrat.* Sans IA, la triche rapporte 15,68 jetons. Avec l'IA, 7 alertes bloquent les fausses mesures et le gain tombe à 0,14.
La blockchain reste valide dans les quatre scénarios. Figures : `docs/images/fig*.png`, rapport : `docs/resultats.html`.

![](docs/images/fig4_gain_frauduleux.png)

**Bilan de la démo console avec contrat et quota de 8 kWh** (`python scripts/demo_console.py --fraud`, scikit-learn installé ; sans scikit-learn, le repli par créneau horaire donne des soldes très proches, par exemple 1072,05 jetons pour Maison Delta) :

```text
══════════ BILAN DE LA JOURNÉE ══════════
Foyer                Vendu (kWh)  Acheté (kWh)  Solde (jetons)
Maison Alpha                7.04          0.00         1105.66
Maison Beta                 0.33          8.88          871.75
Appartement Gamma           0.00          3.30          950.46
Maison Delta                4.81          0.00         1072.13

Échanges : 62 | alertes IA : 7 | refus du contrat : 0 | blocs : 74
Énergie vendue = énergie achetée : OUI
Jetons conservés (4 × 1000)      : OUI
Blockchain valide                : OUI ✅
```

---

## 13. Limites et perspectives

**Limites**
- Compteurs, météo et données de l'IA **simulés** ; les performances de l'IA sont élevées par construction.
- Le réseau est **un seul nœud Hardhat local** : il reproduit le fonctionnement d'Ethereum (blocs, transactions, gas, signatures MetaMask) mais **sans pairs ni consensus distribué**. Ce n'est pas un réseau public.
- Le contrat est déployé sur **Sepolia** (réseau de test), mais pas sur un réseau principal ; **le dashboard ne fonctionne que sur Hardhat local** (§6.9).
- Les transactions du simulateur sont envoyées depuis les comptes déverrouillés de Hardhat ; seuls les achats faits via MetaMask sont signés par un portefeuille.
- Chaque réinitialisation du dashboard déploie une **nouvelle instance** du contrat sur le même nœud (l'historique des anciennes reste dans la chaîne).
- `chain.py` est un client **écrit pour ce projet** (bibliothèque standard) ; `Web3Ledger` (web3.py) n'a jamais été exécuté.
- Prix fixe (15 jetons/kWh), pas de marché dynamique ni de pertes en ligne ; seule la sur-déclaration est détectée.

**Sepolia.** Le même contrat a été déployé et testé sur Sepolia (§6.9). Le dashboard n'y tourne pas : il envoie des centaines de transactions et nécessiterait des clés, des fonds de test et une configuration réseau dédiés. Hardhat reste donc le réseau principal de la démonstration.

**Perspectives** : dashboard relié à Sepolia (signature par clés propres), vérification du code sur Etherscan, vrais compteurs (MQTT/Linky), plusieurs nœuds, prix dynamique, oracles pour les mesures, modèles météo réels, stockage (batteries), signature des mesures par les compteurs.

---

## 14. Glossaire

| Terme | Sens |
|---|---|
| kWc | puissance crête d'une installation solaire |
| kWh / Wh | énergie ; le contrat compte en Wh (entiers) |
| Smart contract | programme stocké sur une blockchain qui applique des règles automatiquement |
| Hash (SHA-256) | empreinte d'une donnée ; change entièrement si la donnée change |
| Quota | plafond de vente par jour et par foyer |
| Random Forest | ensemble d'arbres de décision dont on moyenne les prédictions |
| R² / MAE / RMSE | mesures de qualité d'une prévision |
| Faux positif | alerte déclenchée à tort sur un foyer qui ne triche pas |
| Remix | éditeur en ligne pour écrire, déployer et appeler du Solidity |
| Blockchain Ethereum | registre de blocs liés par leur hash, répliqué sur un réseau |
| Hardhat | outil de développement qui compile le Solidity et fournit un nœud Ethereum local (20 comptes de test) |
| Wallet / MetaMask | portefeuille qui garde les clés privées et **signe** les transactions |
| Transaction | ordre signé (ici : appeler une fonction du contrat), minée dans un bloc |
| Gas | coût de calcul d'une transaction ; une transaction annulée consomme du gas |
| Revert | annulation d'une transaction par le contrat (ex. quota dépassé) |
| ABI | description des fonctions du contrat, nécessaire pour encoder les appels |
| JSON-RPC | protocole HTTP/JSON pour parler à un nœud Ethereum (`eth_sendTransaction`…) |
| Explorateur de blocs | page qui affiche blocs, transactions et adresses (ici dans le dashboard) |
| Testnet (Sepolia) | réseau public d'essai avec des ETH sans valeur ; le contrat y est déployé (§6.9) |
| chainId | identifiant du réseau (31337 pour Hardhat) |

---

## 15. Auteurs et outils

Projet pédagogique réalisé dans le cadre du mini-projet IASER, filière MPIASER, par Tasnim Wardeni et Nada Mahjoub.

Outils utilisés : Python, numpy, scikit-learn, Solidity, Hardhat (Node.js), MetaMask, Remix, HTML/JavaScript, Streamlit, GitHub Actions.
