const { expect } = require("chai");
const { ethers } = require("hardhat");
const { string } = require("hardhat/internal/core/params/argumentTypes");
const {
    loadFixture
  } = require("@nomicfoundation/hardhat-toolbox/network-helpers");

const tokens = (n) => {
    return ethers.utils.parseUnits(n.toString(), 'ether');
}

describe("Arbitrage Swap", () => {
    async function initializeContracts() {
        const BrobitrageContract = await hre.ethers.getContractFactory('Brobitrage');
        const brobitrage = await BrobitrageContract.deploy();
        await brobitrage.waitForDeployment()

        return { brobitrage }
    }
    
    it('Executes a Flash Loan and swaps USDC for stETH collateral', async () => {
        const { brobitrage } = await loadFixture(initializeContracts);
        let toToken = "0xae7ab96520DE3A18E5e111B5EaAb095312D7fE84", // stETH Mainnet
            fromToken = "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48", // USDC Mainnet
            amount = 1 * 10^18 // 1 Ether in wei

        let transaction = await brobitrage
            .executeArbitrage(fromToken, toToken, amount)
        let result = transaction.wait()

        await expect(transaction).to.emit(brobitrage, 'ArbitrageSuccessful')
            .withArgs(fromToken, toToken, amount)
    })
})

