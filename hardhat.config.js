require("@nomicfoundation/hardhat-toolbox");

task("arbitrage", "Executes an arbitrage")
  .addParam("token0", "The buy token address")
  .addParam("token1", "The sell token address")
  .addParam("amount", "Amount to execute")
  .addParam("buyExchange", "Buy exchange code")
  .addParam("sellExchange", "Sell exchange code")
  .addParam("blockNumber", "Block number")
  .setAction(async (taskArgs) => {
    console.log("@@@@@@@@@@ Executing arbitrage task @@@@@@@@@@")
    console.log(taskArgs.token0, taskArgs.token1, taskArgs.amount, 
                taskArgs.buyExchange, taskArgs.sellExchange, taskArgs.blockNumber)
    
    const { executeArbitrage, _initialize } = require("./scripts/arbitrage_runner")
    arbitrageContract = await initialize(taskArgs.blockNumber)
    await executeArbitrage(arbitrageContract, taskArgs.token0, taskArgs.token1, taskArgs.amount, 
                     taskArgs.buyExchange, taskArgs.sellExchange)

    console.log("####### Finished execution #######");
  })

/** @type import('hardhat/config').HardhatUserConfig */
module.exports = {
  solidity: "0.8.24",
  networks: {
    hardhat: {
      forking: {
        url: "https://mainnet.infura.io/v3/346b7bbea8654bceb64ab5f09cfae845",
        blockNumber: 19582097
        // blockNumber: 19567097
      }
    }
  }
};
