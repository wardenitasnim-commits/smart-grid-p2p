# ☀️ Smart Grid P2P : partage d'énergie solaire entre foyers

> **Mini-projet IASER, Proposition 2.** Des foyers équipés de panneaux solaires s'échangent leur surplus d'électricité
> **automatiquement**, grâce à un **smart contract**, avec un historique **infalsifiable** (blockchain) et une **IA** qui
> prévoit la production et détecte les compteurs frauduleux.

[![tests](../../actions/workflows/tests.yml/badge.svg)](../../actions)

**Auteurs :** Tasnim Wardeni et Nada Mahjoub (binôme), filière MPIASER, 2026

**Lancement rapide :** `python scripts/serve_dashboard.py`, puis http://localhost:8000 et le bouton **Journée complète**. Les données affichées sont calculées par le code Python du projet.

![Dashboard](docs/images/dashboard_fraude_ia.png)

---

## Sommaire

1. [Le projet en bref](#1-le-projet-en-bref)
2. [Correspondance avec le cahier des charges](#2-correspondance-avec-le-cahier-des-charges)
3. [Fonctionnement de A à Z](#3-fonctionnement-de-a-à-z)
4. [Architecture du code](#4-architecture-du-code)
5. [Le smart contract](#5-le-smart-contract-contractsenergyp2psol)
6. [La blockchain](#6-la-blockchain-locale)
7. [L'intelligence artificielle](#7-lintelligence-artificielle)
8. [Interfaces](#8-interfaces)
9. [Installation et lancement](#9-installation-et-lancement)
10. [Tests](#10-tests)
11. [Résultats](#11-résultats)
12. [Limites et perspectives](#12-limites-et-perspectives)
13. [Glossaire](#13-glossaire)
14. [Auteurs et outils](#14-auteurs-et-outils)

---

## 1. Le projet en bref

**Problème.** Un foyer qui produit plus d'électricité solaire qu'il n'en consomme revend aujourd'hui son surplus au réseau,
à bas prix. Son voisin, lui, achète au prix fort. Un échange direct entre voisins est plus avantageux pour les deux.

**Solution simulée.** Quatre foyers virtuels, des compteurs intelligents simulés (type Linky), et une plateforme qui :

1. mesure toutes les 30 minutes la production et la consommation de chaque foyer ;
2. repère qui a un **surplus** et qui a un **besoin** ;
3. fait exécuter l'échange par un **smart contract** (vérifie solde, quota, transfère les jetons) ;
4. inscrit chaque échange dans une **blockchain** (chaînage SHA-256) ;
5. fait contrôler les mesures par une **IA** : si un compteur déclare bien plus que ce que la météo permet, la mesure est bloquée.

| Foyer | Panneaux | Particularité |
|---|---|---|
| Maison Alpha | 6 kWc | grosse production |
| Maison Beta | 4 kWc | véhicule électrique (recharge 3,7 kW de 12h à 16h) |
| Appartement Gamma | 0 kWc | pur consommateur |
| Maison Delta | 5 kWc | peut tricher (scénario de fraude) |

Paramètres : de 6h à 20h par pas de 30 min, prix 15 jetons/kWh, 1000 jetons par foyer au départ.

> ⚠️ Tout est **simulé** : pas de vrais compteurs, pas de réseau Ethereum public. Voir [Limites](#12-limites-et-perspectives).

---

## 2. Correspondance avec le cahier des charges

| Exigence de la proposition | Où c'est réalisé | Comment le vérifier |
|---|---|---|
| Compteurs Linky simulés pour 3-4 foyers | `smartgrid/solar.py`, `smartgrid/simulation.py` (classe `Household`) | `python scripts/demo_console.py` |
| Tableau de bord temps réel | `web/dashboard.html` (HTML/JS) alimenté par `scripts/serve_dashboard.py` (Python) ; `app.py` (Streamlit) en option | lancer le serveur, **Lecture automatique** |
| Smart contract : échange si surplus + besoin | `contracts/EnergyP2P.sol` (`declareSurplus`, `buyEnergy`) | Remix, ou `smartgrid/ledger.py` |
| Soldes, quotas, transferts de jetons | `EnergyP2P.sol` (`dailyQuotaWh`, `soldTodayWh`, tokens) | test `test_quota_journalier_respecte` |
| Historique immuable des transactions | `Blockchain` dans `smartgrid/simulation.py` (hash SHA-256) | bouton **Falsifier un ancien échange** |
| Back-end Python | package `smartgrid/` | `python tests/test_smartgrid.py` |
| Solidity | `contracts/EnergyP2P.sol` (compilable dans Remix) | voir section 5 |
| Interface web simple (HTML/JS ou Streamlit) | `web/dashboard.html` + serveur Python `scripts/serve_dashboard.py` (et `app.py`) | section 8 |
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
6. **Contrat** : pour chaque paire, `buyEnergy` vérifie (dans cet ordre) vendeur inscrit, pas d'auto-achat, quantité > 0, énergie disponible, **quota journalier**, jetons suffisants. Sinon l'échange est **refusé**.
7. **Blockchain** : chaque échange accepté devient un bloc dont le hash dépend du bloc précédent.
8. **Affichage** : le dashboard montre soldes, courbes, échanges, alertes, validité de la chaîne.

---

## 4. Architecture du code

```mermaid
flowchart LR
    subgraph Données
      S[solar.py<br/>météo + production]
    end
    subgraph Cœur
      SIM[simulation.py<br/>Household, Blockchain, SmartGrid]
      L[ledger.py<br/>PythonLedger / Web3Ledger]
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
    SIM --> API
    API --> D
    SIM --> ST
    SIM --> CO
    SIM --> NB
```

```
smart-grid-p2p/
├── contracts/EnergyP2P.sol        # smart contract Solidity
├── smartgrid/                     # package Python (le cœur)
│   ├── solar.py                   #   météo + modèle physique de production
│   ├── ai_forecast.py             #   IA : prévision + seuil de fraude
│   ├── ledger.py                  #   pont vers le contrat (Python ou web3)
│   ├── simulation.py              #   foyers, blockchain, appariement
│   ├── webapi.py                  #   API JSON qui publie la simulation Python
│   └── experiments.py             #   4 scénarios comparés
├── web/dashboard.html             # interface HTML/JS (affiche les données du serveur Python, ou mode autonome)
├── app.py                         # interface Streamlit
├── scripts/
│   ├── demo_console.py            #   démo temps réel en terminal
│   ├── serve_dashboard.py         #   serveur web local (bibliothèque standard)
│   └── generate_report.py         #   figures + docs/resultats.html
├── tests/test_smartgrid.py        # 12 tests automatiques
├── notebooks/                     # version Colab pas à pas
├── docs/                          # ARCHITECTURE, DEMO, images, résultats
└── .github/workflows/tests.yml    # tests automatiques à chaque push
```

| Module | Rôle | Classes / fonctions clés |
|---|---|---|
| `solar.py` | Génère météo et production | `Weather`, `pv_output_per_kwp` |
| `ai_forecast.py` | Entraîne et utilise l'IA | `SolarForecaster`, `HourlyRegression` |
| `ledger.py` | Exécute les règles du contrat | `PythonLedger`, `Web3Ledger`, `make_ledger` |
| `simulation.py` | Orchestre la simulation | `Household`, `Blockchain`, `SmartGrid` |
| `webapi.py` | Publie la simulation Python en JSON pour le dashboard | `Session` |
| `experiments.py` | Compare avec/sans fraude, avec/sans IA | `run_scenarios` |

Détails et choix de conception : [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

---

## 5. Le smart contract (`contracts/EnergyP2P.sol`)

Solidity `^0.8.20`. Il stocke pour chaque foyer : nom, jetons, énergie disponible, quota journalier, énergie déjà vendue.

| Fonction | Rôle |
|---|---|
| `registerHousehold(account, name, initialTokens, quotaWh)` | inscrit un foyer |
| `setQuota(account, quotaWh)` | change le quota journalier |
| `declareSurplus(Wh)` | le vendeur déclare de l'énergie disponible |
| `buyEnergy(seller, energyWh, pricePerKwh)` | l'acheteur achète : contrôles puis transfert de jetons |
| `resetDay()` | remet les compteurs de quota à zéro |
| `remainingQuotaWh(seller)` | quota restant |

Chaque échange émet un événement et est ajouté au tableau `trades[]` (historique on-chain).
Le prix total est `Wh × prix / 1000` ; Solidity n'a pas de décimales, d'où le choix d'unités entières (Wh).

**Deux implémentations des mêmes règles, dans `ledger.py` :**

- `PythonLedger` : règles réimplémentées en Python, testées automatiquement (par défaut) ;
- `Web3Ledger` : compile et exécute le **vrai** `.sol` sur une blockchain locale (`eth-tester`), si `web3` est installé.

> Le contrat a été compilé, déployé et testé dans **Remix IDE** (VM Prague, compilateur 0.8.39) : inscription, achat, refus pour quota dépassé (`Quota journalier depasse`), voir ci-dessous.
> Le chemin `Web3Ledger` n'a pas été exécuté dans l'environnement de développement (voir [Limites](#12-limites-et-perspectives)).

**Tests réalisés dans Remix** (https://remix.ethereum.org, environnement *Remix VM* Prague, compilateur 0.8.39).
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

## 6. La blockchain locale

Classe `Blockchain` (`simulation.py`). Chaque bloc contient : index, horodatage, données, **hash du bloc précédent**, hash propre (SHA-256).

```
Bloc 0 (genèse) ◄── Bloc 1 ◄── Bloc 2 ◄── ...
hash0               prev=hash0   prev=hash1
```

`is_valid()` recalcule tous les hash : modifier un ancien bloc change son hash, donc casse le lien avec le suivant.
**Démo :** bouton « Falsifier un ancien échange » ou `python scripts/demo_console.py --tamper` → « NON ❌ la falsification est détectée ».

Ce n'est pas un réseau décentralisé : c'est une chaîne de hash locale qui illustre le principe d'immuabilité.

---

## 7. L'intelligence artificielle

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

## 8. Interfaces

| Interface | Lancement | Source des données |
|---|---|---|
| **Dashboard web alimenté par Python** (recommandé) | `python scripts/serve_dashboard.py` puis http://localhost:8000 | **le code Python du projet** (`SmartGrid`, contrat, blockchain, IA) |
| `scripts/demo_console.py` | `python scripts/demo_console.py` | code Python, affichage dans le terminal |
| `web/dashboard.html` seul (mode autonome) | double-clic | copie de la logique en JavaScript, calculée dans le navigateur (aucune installation) |
| `app.py` (Streamlit) | `streamlit run app.py` | code Python (nécessite Streamlit et pandas) |
| `notebooks/Presentation_Simulation.ipynb` | Google Colab | code Python |

**Comment le dashboard est relié au code.** `scripts/serve_dashboard.py` démarre un petit serveur web avec la seule bibliothèque
standard de Python (donc rien à installer). Il garde en mémoire une `SmartGrid` et expose une API JSON
(`smartgrid/webapi.py`) : `/api/reset`, `/api/step`, `/api/day`, `/api/tamper`, `/api/state`. Chaque clic du navigateur appelle le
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

## 9. Installation et lancement

**Option A : dashboard seul, zéro installation.** Ouvrir `web/dashboard.html` dans Chrome, Edge ou Firefox (mode autonome, simulation JavaScript).

**Option B : Python (3.10+).**
```bash
git clone https://github.com/wardenitasnim-commits/smart-grid-p2p.git
cd smart-grid-p2p
python -m venv .venv
.venv\Scripts\Activate.ps1          # Windows PowerShell  (Linux/Mac : source .venv/bin/activate)
pip install -r requirements.txt
python tests/test_smartgrid.py      # 12 tests
python scripts/demo_console.py      # démo temps réel (terminal)
python scripts/serve_dashboard.py   # dashboard web alimenté par Python : http://localhost:8000
# facultatif : streamlit run app.py
```
Seul `numpy` est indispensable : sans scikit-learn, l'IA bascule sur son repli.
Sous Windows avec *Smart App Control*, certaines bibliothèques (pandas) peuvent être bloquées : utiliser l'option A, la console, ou Colab.

**Options de la démo console :**
```bash
python scripts/demo_console.py --fraud              # Delta triche, l'IA détecte
python scripts/demo_console.py --fraud --no-ai      # la fraude passe inaperçue
python scripts/demo_console.py --quota-kwh 3        # quota de vente limité à 3 kWh par foyer
python scripts/demo_console.py --manual             # un pas à chaque Entrée
python scripts/demo_console.py --fraud --tamper     # + falsification de la blockchain
python scripts/demo_console.py --web3               # vrai contrat Solidity (si web3 installé)
```

**Option C : Google Colab.** Ouvrir `notebooks/Presentation_Simulation.ipynb`, exécuter la première cellule (clone du dépôt).

**Option D : vrai contrat via web3 (facultatif).**
```bash
pip install web3 "eth-tester[py-evm]" py-solc-x     # internet requis (compilateur Solidity)
python scripts/demo_console.py --web3
```

---

## 10. Tests

`python tests/test_smartgrid.py` (ou `python -m pytest tests`) : **12 tests**, également lancés par GitHub Actions.

| Famille | Ce qui est vérifié |
|---|---|
| Simulation | énergie vendue = achetée ; jetons conservés (4 × 1000) |
| Blockchain | chaîne valide, puis invalide si un bloc est modifié |
| IA | bat les modèles de référence ; < 1 % de faux positifs ; fraude détectée et gain annulé ; repli sans scikit-learn |
| API web | les données publiées au dashboard sont identiques à celles de `SmartGrid` |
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
Tous les tests passent ✅  (12 tests)
```

---

## 11. Résultats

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

## 12. Limites et perspectives

**Limites**
- Données et compteurs **simulés** ; les performances de l'IA sont élevées par construction.
- Blockchain **locale** (chaînage de hash), pas de consensus ni de réseau décentralisé ; le contrat est testé dans Remix et via une chaîne de test, pas sur un réseau public.
- `Web3Ledger` (exécution automatisée du vrai `.sol`) n'a pas été lancé dans l'environnement de développement ; les mêmes règles sont couvertes par `PythonLedger` et vérifiées à la main dans Remix.
- Prix fixe (15 jetons/kWh), pas de marché dynamique ni de pertes en ligne.
- La fraude détectée est une surproduction déclarée ; une sous-déclaration ou des attaques plus subtiles ne sont pas traitées.

**Perspectives** : vrais compteurs (MQTT/Linky), réseau de test Ethereum (Sepolia), prix dynamique selon l'offre et la demande,
oracles pour les mesures, modèles météo réels, stockage (batteries), authentification des compteurs par signature.

---

## 13. Glossaire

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
| Remix | éditeur en ligne pour écrire et tester du Solidity |

---

## 14. Auteurs et outils

Projet pédagogique réalisé dans le cadre du mini-projet IASER, filière MPIASER, par Tasnim Wardeni et Nada Mahjoub.

Outils utilisés : Python, numpy, scikit-learn, Solidity/Remix, HTML/JavaScript, Streamlit, GitHub Actions et un assistant d'IA pour l'aide au développement.
