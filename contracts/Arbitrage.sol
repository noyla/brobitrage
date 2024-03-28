// SPDX-License-Identifier: UNLICENSED
pragma solidity ^0.8.4;

import "@openzeppelin/contracts/utils/ReentrancyGuard.sol";
import "@balancer-labs/v2-interfaces/contracts/vault/IVault.sol";
import "@balancer-labs/v2-interfaces/contracts/vault/IFlashLoanRecipient.sol";
import "./Ownable.sol";
import "./Consts.sol";

contract ArbitrageContract is ReentrancyGuard, Ownable {
    IVault private vault;
    ISwapper private uniswapExchange;
    ISwapper private sushiswapExchange;
    
    constructor(address _vaultAddress, address _uniswapAddress, address _sushiswapAddress) public {
        vault = IVault(vaultAddress);
        uniswapExchange = ISwapper(_uniswapAddress);
        sushiswapExchange = ISwapper(_sushiswapAddress);
    }

    function execute(Consts.Exchanges buyExchange, Consts.Exchanges sellExchange, 
                     address fromToken, address toToken, uint256 amountIn) external nonReentrant
    returns (uint256 amountOut) {
        console.log("Requesting Flash Loan");
        
        // Prepare the opportunity params
        bytes memory _userData = abi.encode(buyExchange, sellExchange, fromToken, toToken, amountIn);
        IERC20[] memory tokens = new IERC20[](1);
        tokens[0] = IERC20(fromToken);
        uint256[] memory amounts = new uint256[](1);
        amounts[0] = amountIn;
        console.log("Params: tokens %s amounts %s", address(tokens[0]), amounts[0]);

        // Request the Flash Loan
        vault.flashLoan(this, tokens, amounts, _userData);
    }

    function receiveFlashLoan(
        IERC20[] memory tokens,
        uint256[] memory amounts,
        uint256[] memory feeAmounts,
        bytes memory userData
    ) external override {
        console.log("######## Flash loan received ########");
        console.log("Fees to repay: %s", feeAmounts[0]);
        require(msg.sender == vaultAddress, "Received flash loan from unfamiliar sender");

        // Perform the swaps
        // Swap fromToken to toToken in exchange 1

        // Swap toToken to fromToken in exchange 2

        // Check profit & Repay loan

    }
}