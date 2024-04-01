require("@nomicfoundation/hardhat-toolbox");

/** @type import('hardhat/config').HardhatUserConfig */
module.exports = {
  solidity: "0.8.24",
  networks: {
    hardhat: {
      forking: {
        url: "https://mainnet.infura.io/v3/346b7bbea8654bceb64ab5f09cfae845",
        blockNumber: 19108413
      }
    }
  }
};
