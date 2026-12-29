// Runs on a plain local chain (no RPC key) against the real Uniswap V2 bytecode:
//   npx hardhat test test/Security.js
const { expect } = require("chai");
const { ethers } = require("hardhat");
const Factory = require("@uniswap/v2-core/build/UniswapV2Factory.json");
const Router = require("@uniswap/v2-periphery/build/UniswapV2Router02.json");
const WETH9 = require("@uniswap/v2-periphery/build/WETH9.json");

const eth = (n) => ethers.parseEther(String(n));
const UNI = 0, SUSHI = 1;

describe("Arbitrage security", () => {
    let owner, stranger, weth, token, vault, arbitrage, uni, sushi;

    async function deploy(json, ...args) {
        const code = json.bytecode || json.evm.bytecode.object;
        const factory = new ethers.ContractFactory(json.abi, code.startsWith("0x") ? code : "0x" + code, owner);
        const contract = await factory.deploy(...args);
        await contract.waitForDeployment();
        return contract;
    }

    async function addPool(router, erc20, wethAmount, tokenAmount, from) {
        await weth.connect(from).approve(router.target, wethAmount);
        await erc20.connect(from).approve(router.target, tokenAmount);
        await router.connect(from).addLiquidity(weth.target, erc20.target, wethAmount, tokenAmount, 
                                                0, 0, from.address, 99999999999);
    }

    const encode = (buy, sell, from, to, amount) => ethers.AbiCoder.defaultAbiCoder().encode(
        ["uint8", "uint8", "address", "address", "uint256"], [buy, sell, from, to, amount]);

    beforeEach(async () => {
        [owner, stranger] = await ethers.getSigners();
        weth = await deploy(WETH9);
        await weth.deposit({ value: eth(1000) });
        await weth.connect(stranger).deposit({ value: eth(10) });
        uni = await deploy(Router, (await deploy(Factory, owner.address)).target, weth.target);
        sushi = await deploy(Router, (await deploy(Factory, owner.address)).target, weth.target);

        // Token is 10% cheaper on Sushiswap
        token = await ethers.deployContract("MockToken", [eth(1e6)]);
        await addPool(uni, token, eth(100), eth(100000), owner);
        await addPool(sushi, token, eth(100), eth(110000), owner);

        vault = await ethers.deployContract("MockVault");
        await weth.transfer(vault.target, eth(100));
        const swapper = await ethers.deployContract("Swapper", [uni.target, sushi.target]);
        arbitrage = await ethers.deployContract("ArbitrageContract", [vault.target, swapper.target]);
    });

    it("still executes a profitable arbitrage, repeatedly", async () => {
        const tx = await arbitrage.executeArbitrage(SUSHI, UNI, weth.target, token.target, eth(1));
        console.log("      gas used:", (await tx.wait()).gasUsed.toString());
        const first = await weth.balanceOf(arbitrage.target);
        expect(first).to.be.gt(0);
        await arbitrage.executeArbitrage(SUSHI, UNI, weth.target, token.target, eth(1));
        expect(await weth.balanceOf(arbitrage.target)).to.be.gt(first);
    });

    it("reverts an unprofitable arbitrage", async () => {
        await expect(arbitrage.executeArbitrage(UNI, SUSHI, weth.target, token.target, eth(1)))
            .to.be.revertedWith("Unprofitable arbitrage");
    });

    it("only lets the owner withdraw", async () => {
        await weth.transfer(arbitrage.target, eth(5));
        await expect(arbitrage.connect(stranger).withdrawTokenFunds(weth.target, eth(5), stranger.address))
            .to.be.revertedWith("Ownable: caller is not the owner");
        await arbitrage.withdrawTokenFunds(weth.target, eth(2), stranger.address);
        expect(await weth.balanceOf(arbitrage.target)).to.equal(eth(3));
        // The recipient must not keep an allowance over what is left
        expect(await weth.allowance(arbitrage.target, stranger.address)).to.equal(0);
    });

    it("rejects a flash loan the owner did not request", async () => {
        await weth.transfer(arbitrage.target, eth(5));
        const evil = await ethers.deployContract("MockToken", [eth(1000)], stranger);
        await addPool(uni, evil, eth("0.01"), eth(1), stranger);
        await addPool(sushi, evil, eth("0.01"), eth(1), stranger);
        const forged = encode(UNI, SUSHI, weth.target, evil.target, eth(5));
        const attack = () => vault.connect(stranger).flashLoan(arbitrage.target, [weth.target], [1], forged);

        await expect(attack()).to.be.revertedWith("Flash loan not requested by owner");
        // ...and also after a legitimate run, including a replay of its exact parameters
        await arbitrage.executeArbitrage(SUSHI, UNI, weth.target, token.target, eth(1));
        await expect(attack()).to.be.revertedWith("Flash loan not requested by owner");
        await expect(vault.connect(stranger).flashLoan(arbitrage.target, [weth.target], [eth(1)],
            encode(SUSHI, UNI, weth.target, token.target, eth(1))))
            .to.be.revertedWith("Flash loan not requested by owner");
        expect(await weth.balanceOf(arbitrage.target)).to.be.gt(eth(5));
    });

    it("rejects direct calls to receiveFlashLoan", async () => {
        await expect(arbitrage.connect(stranger).receiveFlashLoan([weth.target], [1], [0], "0x"))
            .to.be.revertedWith("Received flash loan from unfamiliar sender");
    });
});
