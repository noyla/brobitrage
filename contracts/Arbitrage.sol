// SPDX-License-Identifier: UNLICENSED
pragma solidity ^0.8.4;

import "@openzeppelin/contracts/utils/ReentrancyGuard.sol";
import "@balancer-labs/v2-interfaces/contracts/vault/IVault.sol";
import "@balancer-labs/v2-interfaces/contracts/vault/IFlashLoanRecipient.sol";
import "./Ownable.sol";
import "./Consts.sol";
import {Swapper, ISwapper} from "./Swapper.sol";
import "hardhat/console.sol";

error RepayFailed(address to, address token, uint256 amount);

contract ArbitrageContract is IFlashLoanRecipient, ReentrancyGuard, Ownable {
    IVault private vault;
    ISwapper private swapRouter;

    event LoanReceived(address token, uint256 amount, address user, address collateral);
    event ArbitrageSuccessful(address fromToken, address toToken, uint256 amount);
    
    constructor(address _vaultAddress, ISwapper _swapRouter) {
        console.log("Vault address: %s", _vaultAddress);
        vault = IVault(_vaultAddress);
        swapRouter = _swapRouter;
    }

    function executeArbitrage(Consts.Exchanges buyExchange, Consts.Exchanges sellExchange, 
                     address fromToken, address toToken, uint256 amountIn) 
    external nonReentrant onlyOwner {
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
        require(msg.sender == address(vault), "Received flash loan from unfamiliar sender");

        // Extract params from user defind data
        (Consts.Exchanges buyExchange, Consts.Exchanges sellExchange, address fromToken, 
        address toToken, uint256 amountIn) = 
         abi.decode(userData, (Consts.Exchanges, Consts.Exchanges, address, address, uint256));

        // Approve the swap router to pull the funds.
        _approveSwapper(fromToken, amountIn);
        uint buyAmountOut;
        uint sellAmountOut;
        if (buyExchange == Consts.Exchanges.UNISWAP) {
            // Swap fromToken to toToken in uniswap
            buyAmountOut = swapRouter.swap(Consts.Exchanges.UNISWAP, fromToken, toToken, amountIn);

            // Swap toToken to fromToken in sushiswap
            if (sellExchange == Consts.Exchanges.SUSHISWAP) {
                // Approve the swap router to pull the funds.
                _approveSwapper(toToken, amountIn);
                sellAmountOut = swapRouter.swap(Consts.Exchanges.SUSHISWAP, toToken, 
                                                fromToken, buyAmountOut);
            }

        } else if (buyExchange == Consts.Exchanges.SUSHISWAP) {
            // Swap fromToken to toToken in sushiswap
            buyAmountOut = swapRouter.swap(Consts.Exchanges.SUSHISWAP, fromToken, toToken, amountIn);

            // Swap toToken to fromToken in uniswap
            if (sellExchange == Consts.Exchanges.UNISWAP) {
                _approveSwapper(toToken, amountIn);
                sellAmountOut = swapRouter.swap(Consts.Exchanges.UNISWAP, toToken, fromToken, buyAmountOut);
            }
        }

        // Check profit & Repay loan
        uint256 profit = sellAmountOut - amounts[0] - feeAmounts[0];
        require (profit > 0, "Unprofitable arbitrage");
        _repayLoan(tokens, amounts, feeAmounts);
        
        console.log("######## Flash loan repayed ########");
        console.log("Final balance of fromToken (wei) %s", IERC20(fromToken).balanceOf(address(this)));
        console.log("Final balance of toToken (wei) %s", IERC20(toToken).balanceOf(address(this)));
        emit ArbitrageSuccessful(fromToken, toToken, amounts[0]);
    }

    function _repayLoan(IERC20[] memory tokens, uint256[] memory amounts, 
                        uint256[] memory feeAmounts) private {
        // Repay the loan
        uint256 amountToRepay = 0;
        for (uint i = 0; i < tokens.length; i++) {
            amountToRepay = amounts[i] + feeAmounts[i];
            console.log("Amount to repay %s in wei currency in token %s", amountToRepay, i);
            console.log("Balance of token %s (wei)", IERC20(tokens[i]).balanceOf(address(this)));
            require(tokens[i].balanceOf(address(this)) >= amountToRepay, "Insufficient funds to repay loan");
            require(tokens[i].approve(msg.sender, amountToRepay), "Failed to approve loan repayment");
            bool success = tokens[i].transfer(msg.sender, amountToRepay);
            if (!success) {
                // Failed to approve transaction
                revert RepayFailed({
                    to: msg.sender,
                    token: address(tokens[i]),
                    amount: amountToRepay
                });
            }
        }
    }

    function _approveSwapper(address token, uint256 amountIn) private {
        IERC20 tokenERC = IERC20(token);
        console.log("Balance of token before swap (wei) %s", tokenERC.balanceOf(address(this)));
        require(tokenERC.approve(address(swapRouter), amountIn), 
                "Failed to approve swap contract to spend");
    }
}