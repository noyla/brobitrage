require("dotenv").config();
require("@nomicfoundation/hardhat-toolbox");
const helpers = require("./scripts/helpers")

task("arbitrage-single", "Executes an arbitrage")
  .addParam("token0", "The buy token address")
  .addParam("token1", "The sell token address")
  .addParam("amount", "Amount to execute")
  .addParam("buyExchange", "Buy exchange code")
  .addParam("sellExchange", "Sell exchange code")
  .addParam("blockNumber", "Block number")
  .setAction(async (taskArgs) => {
    console.log("@@@@@@@@@@ Executing single arbitrage task @@@@@@@@@@")
    console.log(taskArgs.token0, taskArgs.token1, taskArgs.amount, 
                taskArgs.buyExchange, taskArgs.sellExchange, taskArgs.blockNumber)
    
    const { executeArbitrage, initialize } = require("./scripts/arbitrage_runner")
    arbitrageContract = await initialize(taskArgs.blockNumber)
    await executeArbitrage(arbitrageContract, taskArgs.token0, taskArgs.token1, taskArgs.amount, 
                     taskArgs.buyExchange, taskArgs.sellExchange)

    console.log("####### Finished execution #######");
  })

task("arbitrage-batch", "Executes multiple arbitrages from an input file")
  .addParam("path", "The file path to read from")
  .setAction(async (taskArgs) => {
    console.log("@@@@@@@@@@ Executing batch arbitrage task @@@@@@@@@@")
    console.log(taskArgs.path)
    
    const { executeArbitrage, _deployContracts, _setBlockNumber } = require("./scripts/arbitrage_runner")

    const opportunities = await helpers.readJson(taskArgs.path)
    const arbitrageContract = await _deployContracts()

    let blockNumber = 0

    // Iterate opportunities and run arbitrage
    for (const op of opportunities) {
      if (op.blockNumber != blockNumber) {
        // Initiate the network fork at the desired block number 
        await _setBlockNumber(op.blockNumber)
        blockNumber = op.blockNumber
      }

      await executeArbitrage(arbitrageContract, op.token0, op.token1, 
        op.amount, op.buyExchange, op.sellExchange)
    }

    console.log("####### Finished execution #######");
  })

/** @type import('hardhat/config').HardhatUserConfig */
module.exports = {
  solidity: "0.8.24",
  networks: {
    hardhat: {
      // Without an RPC URL Hardhat runs a plain local chain, which is enough for test/Security.js
      forking: process.env.INFURA_MAINNET_URL ? {
        url: process.env.INFURA_MAINNET_URL,
        blockNumber: 19582097
        // blockNumber: 19567097
      } : undefined
    }
  }
};
