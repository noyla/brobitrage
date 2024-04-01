// We require the Hardhat Runtime Environment explicitly here. This is optional
// but useful for running the script in a standalone fashion through `node <script>`.
//
// You can also run a script with `npx hardhat run <script>`. If you do that, Hardhat
// will compile your contracts, add the Hardhat Runtime Environment's members to the
// global scope, and execute the script.
// import { UNISWAP_ADDRESS, SUSHISWAP_ADDRESS } from "../scripts/consts";
const hre = require("hardhat");
const consts = require("./consts");
// const SUSHISWAP_ADDRESS = require("./consts");

async function main() {
  const vaultAddress = "0xBA12222222228d8Ba445958a75a0704d566BF2C8";
  // const uniswapAddress = "0x7a250d5630B4cF539739dF2C5dAcb4c659F2488D";
  // const sushiswapAddress = "0xd9e1cE17f2641f24aE83637ab66a2cca9C378B9F";

  // Deploy the contracts
  const SwapperContract = await hre.ethers.getContractFactory('Swapper');
  const swapper = await SwapperContract.deploy([consts.UNISWAP_ADDRESS, consts.SUSHISWAP_ADDRESS]);
  const arbitrage = await hre.ethers.deployContract("ArbitrageContract", 
    [vaultAddress, swapper], {});
  await arbitrage.waitForDeployment();

  console.log(
    `Deployed ArbitrageContract contract to ${arbitrage.target}`
  );
  console.log(
    `Deployed Swapper contract to ${swapper.target}`
  );


  // const BrobitrageContract = await hre.ethers.getContractFactory('Brobitrage');
  // const brobitrage = await BrobitrageContract.deploy();
  // await brobitrage.waitForDeployment()
  
  // console.log(
  //   `Deployed Brobitrage contract to ${brobitrage.target}`
  // );
}

// We recommend this pattern to be able to use async/await everywhere
// and properly handle errors.
main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
