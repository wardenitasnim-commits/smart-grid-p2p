# blockchain/

Dossier du réseau blockchain local (Hardhat). Le code Solidity est dans `../contracts/EnergyP2P.sol`,
la configuration dans `../hardhat.config.js`.

- `npx hardhat compile` : compile le contrat. Le résultat (ABI + bytecode) est écrit ici, dans `artifacts/`
  (non versionné : il se régénère). Python lit ce fichier pour déployer le contrat.
- `npx hardhat node` : démarre le réseau (JSON-RPC sur http://127.0.0.1:8545, chainId 31337, 20 comptes de test).
