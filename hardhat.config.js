// Configuration Hardhat : réseau blockchain local (JSON-RPC sur http://127.0.0.1:8545, chainId 31337).
// Les sources Solidity sont dans contracts/, les fichiers compilés (ABI + bytecode) dans blockchain/artifacts/.
module.exports = {
  solidity: "0.8.24",
  paths: {
    sources: "./contracts",
    artifacts: "./blockchain/artifacts",
    cache: "./blockchain/cache",
  },
  networks: {
    hardhat: { chainId: 31337 },
  },
};
