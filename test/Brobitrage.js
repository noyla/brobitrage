const { expect } = require("chai");
const { ethers } = require("hardhat");
const { string } = require("hardhat/internal/core/params/argumentTypes");
const { Web3 } = require('web3');
const cnst = require("../scripts/consts");
const {
    loadFixture
  } = require("@nomicfoundation/hardhat-toolbox/network-helpers");

const tokens = (n) => {
    return ethers.utils.parseUnits(n.toString(), 'ether');
}

describe("Arbitrage Swap", () => {
    async function initializeContracts() {
        // const SwapperContract = await ethers.getContractFactory('Swapper');
        // const swapper = await SwapperContract.deploy([cnst.UNISWAP_ADDRESS, cnst.SUSHISWAP_ADDRESS]);
        const vaultAddress = "0xBA12222222228d8Ba445958a75a0704d566BF2C8";
        // const SwapperContract = await ethers.getContractFactory('Swapper');
        // const swapper = await SwapperContract.deploy(["0x7a250d5630B4cF539739dF2C5dAcb4c659F2488D", "0xd9e1cE17f2641f24aE83637ab66a2cca9C378B9F"], {});
        console.log("######### Deploying Swapper ##########");
        const swapper = await ethers.deployContract("Swapper", 
        ["0x7a250d5630B4cF539739dF2C5dAcb4c659F2488D", "0xd9e1cE17f2641f24aE83637ab66a2cca9C378B9F"], {});
        await swapper.waitForDeployment();
        console.log("######### Deploying Arbitrage Contract ##########");
        const arbitrage = await ethers.deployContract("ArbitrageContract", 
            [vaultAddress, swapper], {});
        await arbitrage.waitForDeployment();
        console.log("######### Deployed ##########");

        return { arbitrage }
    }
    
    it('Executes a Flash Loan and swaps ', async () => {
        console.log("######### Starting ##########");
        const { arbitrage } = await loadFixture(initializeContracts);
        console.log("######### Loaded Fixture ##########");
    
        let fromToken = cnst.WETH,
            // fromToken = "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48", // USDC Mainnet
            // toToken = "0x8798249c2e607446efb7ad49ec89dd1865ff4272", // xSushi Mainnet
            // toToken = "0x00c2999c8b2adf4abc835cc63209533973718eb1", // STATE Mainnet
            toToken = cnst.GOVI,
            
            // amount = 1 * 10^18 swap// 1 Ether in wei
            amount = Web3.utils.toWei(0.1, 'ether') // 1 Ether in wei
            amount = amount.toString()
            // amount = "33726811928800"

        let transaction = await arbitrage
            .executeArbitrage(cnst.Exchanges.Sushiswap, cnst.Exchanges.Uniswap, fromToken, toToken, amount)
        let result = transaction.wait()

        // await expect(transaction).to.emit(brobitrage, 'ArbitrageSuccessful')
        //     .withArgs(fromToken, toToken, amount)
    })
})

