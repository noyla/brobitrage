const env = require("dotenv")
const hre = require("hardhat");
const CONSTS = require("./consts")

async function main() {
    executeArbitrage()
    // transferFunds()
}

async function executeArbitrage() {
    
    const arbitrageContract = await ethers.getContractFactory("ArbitrageContract");
    const contract = pricesContract.attach(
    "" // The deployed contract address
    );

    let transaction = await contract.getPrice(
        "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48") // USDC address
    let result = transaction.wait()
    console.log("Price of USDC is %s", result);
}


async function transferFunds() {
    env.config()
    const { Web3 } = require('web3');
    const web3 = new Web3(new Web3.providers.HttpProvider(process.env.INFURA_MAINNET_URL));
    
    account = web3.eth.accounts.privateKeyToAccount(process.env.HARDHAT_TEST_ACCOUNT_PRIVATE_KEY);
    // accounts = web3.eth.getAccounts()
    console.log(`Sending funds..`);
    web3.eth.getBalance(account.address)
        .then(console.log);
    
    amountWei = 10939318094299
    web3.eth.sendTransaction({
        from: account.address,
        to: '', // Receiver address
        value: Web3.utils.toHex(amountWei),
        // value: Web3.utils.toHex(Web3.utils.toWei(0.05, 'ether')),
    })
    .on('transactionHash', () => {
        console.log(`Finished transferring funds from: ${account.address}`);
    })
    .on('error', () => {
        console.log(`Failed to transfer funds from: ${account.address}`);
    });
}

main().catch((error) => {
    console.error(error);
    process.exitCode = 1;
  });