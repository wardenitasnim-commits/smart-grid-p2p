"""Smart Grid P2P : partage d'énergie solaire entre voisins (smart contract + blockchain + IA).

Modules :
    solar        modèle physique de production solaire et météo simulée
    ai_forecast  prévision de production (IA) et seuil de détection d'anomalie
    ledger       registre d'échanges : vrai smart contract (web3) ou équivalent Python
    simulation   foyers, blockchain locale, appariement, contrôle IA
    experiments  comparaison des 4 scénarios (avec/sans fraude, avec/sans IA)
"""
__version__ = "1.0.0"
