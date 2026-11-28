// SPDX-License-Identifier: UNLICENSED
pragma solidity ^0.8.20;

/// @title EnergyP2P - Plateforme P2P de partage d'énergie solaire (Smart Grid local)
/// @notice Les foyers déclarent leur surplus, achètent l'énergie de leurs voisins avec des jetons,
///         chaque vendeur est limité par un quota journalier, et tout est stocké de façon immuable.
/// @dev Unités : énergie en Wh (entiers, car Solidity n'a pas de nombres décimaux),
///      jetons entiers (1 jeton = 1 centime fictif), prix en jetons par kWh.
contract EnergyP2P {
    struct Household {
        string name;
        bool registered;
        uint256 energyBalance; // énergie mise en vente, en Wh
        uint256 tokenBalance;  // jetons
    }

    struct Trade {
        uint256 id;
        address seller;
        address buyer;
        uint256 energyWh;
        uint256 pricePerKwh; // en jetons
        uint256 totalPrice;  // en jetons
        uint256 timestamp;
    }

    address public owner;
    mapping(address => Household) public households;
    mapping(address => uint256) public dailyQuotaWh; // quota de vente par jour, en Wh
    mapping(address => uint256) public soldTodayWh;  // déjà vendu aujourd'hui, en Wh
    address[] public householdList;
    Trade[] public trades;

    /// @dev Alerte de fraude enregistree dans la blockchain (compteur qui declare plus que la prevision IA)
    struct Alert {
        uint256 id;
        address account;
        uint256 declaredW;  // puissance declaree par le compteur, en W
        uint256 expectedW;  // puissance plausible selon la prevision IA, en W
        uint256 timestamp;
    }
    Alert[] public alerts;

    event HouseholdRegistered(address indexed account, string name, uint256 quotaWh);
    event SurplusDeclared(address indexed account, uint256 energyWh);
    event QuotaUpdated(address indexed account, uint256 quotaWh);
    event DayReset();
    event TradeExecuted(
        uint256 indexed id,
        address indexed seller,
        address indexed buyer,
        uint256 energyWh,
        uint256 totalPrice
    );
    event TokensDeposited(address indexed account, uint256 amount);
    event FraudDetected(uint256 indexed id, address indexed account, uint256 declaredW, uint256 expectedW);

    modifier onlyOwner() {
        require(msg.sender == owner, "Reserve au proprietaire");
        _;
    }

    modifier onlyRegistered() {
        require(households[msg.sender].registered, "Foyer non enregistre");
        _;
    }

    constructor() {
        owner = msg.sender;
    }

    /// @notice Enregistre un foyer avec un solde initial de jetons et un quota de vente journalier (Wh)
    function registerHousehold(
        address account,
        string calldata name,
        uint256 initialTokens,
        uint256 quotaWh
    ) external onlyOwner {
        require(!households[account].registered, "Deja enregistre");
        households[account] = Household(name, true, 0, initialTokens);
        dailyQuotaWh[account] = quotaWh;
        householdList.push(account);
        emit HouseholdRegistered(account, name, quotaWh);
    }

    /// @notice Modifie le quota de vente journalier d'un foyer
    function setQuota(address account, uint256 quotaWh) external onlyOwner {
        require(households[account].registered, "Foyer inconnu");
        dailyQuotaWh[account] = quotaWh;
        emit QuotaUpdated(account, quotaWh);
    }

    /// @notice Remet à zéro les compteurs de vente du jour (appelé au début de chaque journée)
    function resetDay() external onlyOwner {
        for (uint256 i = 0; i < householdList.length; i++) {
            soldTodayWh[householdList[i]] = 0;
        }
        emit DayReset();
    }

    /// @notice Un foyer déclare son surplus solaire (en Wh) mis en vente
    function declareSurplus(uint256 energyWh) external onlyRegistered {
        require(energyWh > 0, "Surplus nul");
        households[msg.sender].energyBalance += energyWh;
        emit SurplusDeclared(msg.sender, energyWh);
    }

    /// @notice L'acheteur (msg.sender) achète de l'énergie à un vendeur : le contrat vérifie tout
    ///         (surplus, quota, jetons) puis exécute le transfert et enregistre l'échange.
    function buyEnergy(
        address seller,
        uint256 energyWh,
        uint256 pricePerKwh
    ) external onlyRegistered {
        require(households[seller].registered, "Vendeur inconnu");
        require(seller != msg.sender, "Auto-achat interdit");
        require(energyWh > 0, "Quantite nulle");
        require(
            households[seller].energyBalance >= energyWh,
            "Surplus insuffisant"
        );
        require(
            soldTodayWh[seller] + energyWh <= dailyQuotaWh[seller],
            "Quota journalier depasse"
        );

        uint256 total = (energyWh * pricePerKwh) / 1000;
        require(
            households[msg.sender].tokenBalance >= total,
            "Jetons insuffisants"
        );

        households[seller].energyBalance -= energyWh;
        soldTodayWh[seller] += energyWh;
        households[seller].tokenBalance += total;
        households[msg.sender].tokenBalance -= total;

        uint256 id = trades.length;
        trades.push(
            Trade(id, seller, msg.sender, energyWh, pricePerKwh, total, block.timestamp)
        );
        emit TradeExecuted(id, seller, msg.sender, energyWh, total);
    }

    /// @notice Le proprietaire (l'operateur du reseau, qui execute l'IA) inscrit une alerte de fraude
    ///         dans la blockchain : elle ne pourra plus etre modifiee ni effacee.
    function reportFraud(address account, uint256 declaredW, uint256 expectedW) external onlyOwner {
        require(households[account].registered, "Foyer inconnu");
        uint256 id = alerts.length;
        alerts.push(Alert(id, account, declaredW, expectedW, block.timestamp));
        emit FraudDetected(id, account, declaredW, expectedW);
    }

    function depositTokens(address account, uint256 amount) external onlyOwner {
        require(households[account].registered, "Foyer inconnu");
        households[account].tokenBalance += amount;
        emit TokensDeposited(account, amount);
    }

    // ---------- Lecture ----------

    function remainingQuotaWh(address account) external view returns (uint256) {
        if (soldTodayWh[account] >= dailyQuotaWh[account]) {
            return 0;
        }
        return dailyQuotaWh[account] - soldTodayWh[account];
    }

    function tokenBalanceOf(address account) external view returns (uint256) {
        return households[account].tokenBalance;
    }

    function energyBalanceOf(address account) external view returns (uint256) {
        return households[account].energyBalance;
    }

    function getAlertCount() external view returns (uint256) {
        return alerts.length;
    }

    function getTradeCount() external view returns (uint256) {
        return trades.length;
    }

    function getHouseholdCount() external view returns (uint256) {
        return householdList.length;
    }
}
