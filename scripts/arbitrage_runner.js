// const env = require("dotenv")
// const hre = require("hardhat");
const network_helpers = require("@nomicfoundation/hardhat-network-helpers");
const CONSTS = require("./consts")
const helpers = require("./helpers")

async function main() {
    console.log("@@@@@@@@ MAIN @@@@@@@@")
    
    executeBatchArbitrage('./test/opportunities.json')
    
    // _parseArguments().then(function(args) {
    //     let token0 = args[0]
    //         token1 = args[1]
    //         amount = args[2]
    //         buyExchange = args[3]
    //         sellExchange = args[4]
    //         blockNumber = args[5]
    // }).then(function(args) {
    //         // ethers = args[6]

    //         arbitrageContract = initialize(args.blockNumber)
    // //         // executeArbitrage(arbitrageContract, token0, token1, amount, buyExchange, sellExchange)
    // })
    
    // transferFunds()
}

async function executeBatchArbitrage(path) {
    try {
        // Load opportunities from json file
        const opportunities = await helpers.readJson(path)

        // Deploy the contracts
        const arbitrageContract = await _deployContracts()
        let blockNumber = 0

        // Iterate opportunities and run arbitrage
        for (const op of opportunities) {
            if (op.blockNumber != blockNumber) {
            // Initiate the network fork at the desired block number 
            await _setBlockNumber(op.blockNumber)
            blockNumber = op.blockNumber
            }
            console.log("Contract address: ", arbitrageContract)
    
            await executeArbitrage(arbitrageContract, op.token0, op.token1, 
            op.amount, op.buyExchange, op.sellExchange)
        }
    } catch(e) {
        console.log(e)
    }
}

async function executeArbitrage(contractAddress, token0, token1, amount, 
                                buyExchange, sellExchange) {
    try {
        const MyContract = await ethers.getContractFactory("ArbitrageContract");
        cont = MyContract.attach(contractAddress)
        let transaction = await cont.executeArbitrage(buyExchange, sellExchange, token0, token1, amount)
        let result = transaction.wait()
    } catch(e) {
        console.log(e)
    }
    
}

async function initialize(blockNumber) {
    await _setBlockNumber(blockNumber)
    return await _deployContracts()
}

async function _deployContracts() {
    try {
        console.log("######### Deploying Swapper ##########");
        const swapper = await ethers.deployContract("Swapper", 
        [CONSTS.UNISWAP_ADDRESS, CONSTS.SUSHISWAP_ADDRESS], {});
        await swapper.waitForDeployment();

        console.log("######### Deploying Arbitrage Contract ##########");
        const arbitrage = await ethers.deployContract("ArbitrageContract", 
            [CONSTS.BALANCER_VAULT_ADDRESS, swapper], {});
        await arbitrage.waitForDeployment();
        console.log("######### Deployed ##########");
        console.log("Address: ", arbitrage.target)
        return arbitrage.target
    } catch(e) {
        console.log(e);
    }
    
}

async function _setBlockNumber(blockNumber) {
    // TODO: Get this working dynamically outside of hardhat.config.js
    // await network_helpers.reset("https://mainnet.infura.io/v3/346b7bbea8654bceb64ab5f09cfae845", 
    //                       parseInt(blockNumber))
    console.log("Finished setting block number")
    // await network_helpers.network.provider.request({
    //     method: "hardhat_reset",
    //     params: [
    //       {
    //         forking: {
    //           url: "https://mainnet.infura.io/v3/346b7bbea8654bceb64ab5f09cfae845",
    //           blockNumber: blockNumber,
    //         },
    //       },
    //     ],
    //   });
}

async function _parseArguments() {
    let token0 = process.argv[3]
        token1 = process.argv[4]
        amount = process.argv[5]
        buyExchange = process.argv[6]
        sellExchange = process.argv[7]
        blockNumber = process.argv[8]
    console.log(token0)
    console.log(token1)
    console.log(amount)
    console.log(buyExchange)
    console.log(sellExchange)
    console.log(blockNumber)
    return [blockNumber, token0, token1, amount, buyExchange, sellExchange]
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

// Check if running this as the main file
if (module.parent == null) {
    main().catch((error) => {
    console.error(error);
    process.exitCode = 1;
  });
}

module.exports = {initialize, executeArbitrage, executeBatchArbitrage, 
                  _deployContracts, _setBlockNumber }