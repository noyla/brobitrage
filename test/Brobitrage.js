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
        // let toToken = "0xae7ab96520DE3A18E5e111B5EaAb095312D7fE84", // stETH Mainnet
        let toToken = "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48", // USDC Mainnet
            // fromToken = "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48", // USDC Mainnet
            // fromToken = "0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2", // wETH Mainnet
            fromToken = "0x6B175474E89094C44Da98b954EedeAC495271d0F", // DAI Mainnet
            // amount = 1 * 10^18 // 1 Ether in wei
            amount = Web3.utils.toWei(1, 'ether') / 4 // 1 Ether in wei
            amount = amount.toString()
            // amount = "12500000"

        let transaction = await arbitrage
            .executeArbitrage(cnst.Exchanges.Uniswap, cnst.Exchanges.Sushiswap, fromToken, toToken, amount)
        let result = transaction.wait()

        // await expect(transaction).to.emit(brobitrage, 'ArbitrageSuccessful')
        //     .withArgs(fromToken, toToken, amount)
    })
})

