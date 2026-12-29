// SPDX-License-Identifier: UNLICENSED
pragma solidity ^0.8.4;

import "@openzeppelin/contracts/utils/ReentrancyGuard.sol";
import "@balancer-labs/v2-interfaces/contracts/vault/IVault.sol";
import "@balancer-labs/v2-interfaces/contracts/vault/IFlashLoanRecipient.sol";
import "./Ownable.sol";
import "./Consts.sol";
import { ISwapper } from "./Swapper.sol";
import "hardhat/console.sol";

contract ArbitrageContract is IFlashLoanRecipient, ReentrancyGuard, Ownable {
    IVault private vault;
    ISwapper private swapper;
    // Hash of the loan request we are waiting for. Zero when no loan is expected.
    bytes32 private pendingLoan;

    event ArbitrageSuccessful(address fromToken, address toToken, uint256 amount, 
                              Consts.Exchanges buyExchange, Consts.Exchanges sellExchange);
    event SwapSuccessful(Consts.Exchanges exchange, address fromToken, 
                         address toToken, uint256 amountIn, uint256 amountOut);
    event WithdrawSuccessful(address tokenAddress, uint256 amount, address to);
    error RepayFailed(address to, address token, uint256 amount);
    
    constructor(address _vaultAddress, ISwapper _swapper) {
        console.log("Vault address: %s", _vaultAddress);
        vault = IVault(_vaultAddress);
        swapper = _swapper;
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
        console.log("Params: loan token - %s, amount - %s", address(tokens[0]), amounts[0]);

        // Request the Flash Loan
        pendingLoan = keccak256(_userData);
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
        // Anyone can ask the vault to send a flash loan here with userData of their choice,
        // so only accept the exact loan executeArbitrage requested, and only once.
        require(pendingLoan != bytes32(0) && keccak256(userData) == pendingLoan, 
                "Flash loan not requested by owner");
        pendingLoan = bytes32(0);

        // Extract params from user defind data
        (Consts.Exchanges buyExchange, Consts.Exchanges sellExchange, address fromToken, 
        address toToken, uint256 amountIn) = 
        abi.decode(userData, (Consts.Exchanges, Consts.Exchanges, address, 
                              address, uint256));

        // Approve the swap router to pull the buy swap funds.
        _approveSwapper(fromToken, amountIn);

        uint buyAmountOut;
        uint sellAmountOut;
        // First swap
        buyAmountOut = swapper.swap(buyExchange, fromToken, toToken, amountIn);
        emit SwapSuccessful(buyExchange, fromToken, toToken, amountIn, buyAmountOut);
        
        // Approve the swap router to pull the sell swap funds.
        _approveSwapper(toToken, buyAmountOut);

        // Second swap
        sellAmountOut = swapper.swap(sellExchange, toToken, fromToken, buyAmountOut);
        emit SwapSuccessful(sellExchange, toToken, fromToken, buyAmountOut, sellAmountOut);
        
        // Check profit & Repay loan
        console.log("Total amount: %s. To repay: %s", sellAmountOut, amounts[0] + feeAmounts[0]);
        require (sellAmountOut > amounts[0] + feeAmounts[0], "Unprofitable arbitrage");
        _repayLoan(tokens, amounts, feeAmounts);
        
        console.log("######## Flash loan repayed ########");
        console.log("Final balance of fromToken %s", IERC20(fromToken).balanceOf(address(this)));
        console.log("Final balance of toToken %s", IERC20(toToken).balanceOf(address(this)));
        emit ArbitrageSuccessful(fromToken, toToken, amounts[0], buyExchange, sellExchange);
    }

    function _repayLoan(IERC20[] memory tokens, uint256[] memory amounts, 
                        uint256[] memory feeAmounts) private {
        // Repay the loan
        uint256 amountToRepay = 0;
        for (uint i = 0; i < tokens.length; i++) {
            amountToRepay = amounts[i] + feeAmounts[i];
            console.log("Amount to repay %s in token %s", amountToRepay, address(tokens[i]));
            console.log("Balance of token %s", IERC20(tokens[i]).balanceOf(address(this)));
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
        // Approve Swapper contract to pull funds and execute the swap
        IERC20 tokenERC = IERC20(token);
        require(tokenERC.approve(address(swapper), amountIn), 
                "Failed to approve swap contract to spend");
    }

    function withdrawTokenFunds(address tokenAddress, uint256 amount, address to) 
    external nonReentrant onlyOwner {
        console.log("Withdrawing token %s to account %s. Amount: %s", 
                    tokenAddress, to, amount);
        IERC20 token = IERC20(tokenAddress);
        uint256 tokenBalance = token.balanceOf(address(this));
        console.log("Balance of recipient for token %s: %s", tokenAddress, token.balanceOf(to));
        
        require(tokenBalance > 0, "No balance for token");

        // No approve here: transfer doesn't need it, and it would leave the recipient
        // with an allowance to pull later profits.
        require(token.transfer(to, amount), "Withdraw transfer failed");
        emit WithdrawSuccessful(tokenAddress, amount, to);
        console.log("Balance of recipient after transfer: %s", token.balanceOf(to));
    }
}