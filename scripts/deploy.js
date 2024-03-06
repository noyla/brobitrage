// We require the Hardhat Runtime Environment explicitly here. This is optional
// but useful for running the script in a standalone fashion through `node <script>`.
//
// You can also run a script with `npx hardhat run <script>`. If you do that, Hardhat
// will compile your contracts, add the Hardhat Runtime Environment's members to the
// global scope, and execute the script.
const hre = require("hardhat");

async function main() {
  // const currentTimestampInSeconds = Math.round(Date.now() / 1000);
  // const unlockTime = currentTimestampInSeconds + 60;

  // const lockedAmount = hre.ethers.parseEther("0.001");
  const vaultAddress = "0xBA12222222228d8Ba445958a75a0704d566BF2C8";
  // const addressProviderAddress = "0x012bAC54348C0E635dCAc9D5FB99f06F24136C9A"; // V3 Sepolia
  // const addressProviderAddress = "0x2f39d218133AFaB8F2B819B1066c7E434Ad94E9e"; // V3 Mainnet
  const addressProviderAddress = "0xB53C1a33016B2DC2fF3653530bfF1848a515c8c5" // V2 Mainnet

  // Deploy our contracts
  const BrobitrageContract = await hre.ethers.getContractFactory('Brobitrage');
  const brobitrage = await BrobitrageContract.deploy();
  await brobitrage.waitForDeployment()
  
  console.log(
    `Deployed Brobitrage contract to ${brobitrage.target}`
  );
}

// We recommend this pattern to be able to use async/await everywhere
// and properly handle errors.
main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
