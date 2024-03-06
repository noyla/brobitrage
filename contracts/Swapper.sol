// SPDX-License-Identifier: UNLICENSED
pragma solidity ^0.8.4;

import "@uniswap/v3-periphery/contracts/interfaces/ISwapRouter.sol";
// import "@uniswap/universal-router/contracts/interfaces/IUniversalRouter.sol";
import "@uniswap/v3-periphery/contracts/libraries/TransferHelper.sol";
import "@uniswap/v3-core/contracts/interfaces/IUniswapV3Factory.sol";
import "@openzeppelin/contracts/utils/ReentrancyGuard.sol";
import "./Ownable.sol";
import "hardhat/console.sol";

interface ISwapper {
    function swap(address, address, uint256) external returns (uint256 amountOut);
}

contract Swapper is ReentrancyGuard, Ownable {
    // Swap Router
    ISwapRouter public immutable router = ISwapRouter(0xE592427A0AEce92De3Edee1F18E0157C05861564);
    
    // Mainnet Universal router
    // ISwapRouter public immutable router = ISwapRouter(0xEf1c6E67703c7BD7107eed8303Fbe6EC2554BF6B);
    
    function swap(address fromToken, address toToken, uint256 amountIn) external nonReentrant
    returns (uint256 amountOut) {
    
        console.log("######## Starting swap ########");
        // TransferHelper.safeApprove(fromToken, address(this), amountIn);
        
        // Transfer the specified amount of in token to this contract.
        console.log("Amount of fromToken in wallet in wei before pulling to swapper: %s", IERC20(fromToken).balanceOf(address(this)));
        TransferHelper.safeTransferFrom(fromToken, msg.sender, address(this), amountIn);
        console.log("Amount of fromToken in wallet in wei after pulling to swapper: %s", IERC20(fromToken).balanceOf(address(this)));
        bool success = true;
        if (!success) {
            revert("Failed to transfer tokens from liquidation contract to swapper");
        }

        // Approve the router to spend the source token to swap.
        TransferHelper.safeApprove(fromToken, address(router), amountIn);
        console.log("AmountIn to swap %s", amountIn);
        console.log("fromToken %s", fromToken);
        console.log("toToken %s", toToken);
        console.log("msg.sender: %s", msg.sender);
        
        // Set amountOutMinimum to 0. In production, use an oracle or other data source to choose a safer value for amountOutMinimum.
        // V3 Router
        ISwapRouter.ExactInputSingleParams memory params =
            ISwapRouter.ExactInputSingleParams({
            tokenIn: fromToken,
            tokenOut: toToken,
            fee: 3000, //TODO: calculate fee tier
            recipient: msg.sender,
            deadline: block.timestamp + 1 hours,
            amountIn: amountIn,
            amountOutMinimum: 1,
            sqrtPriceLimitX96: 0 // Set to 0 to ensure we swap our exact input amount
            });

        // Execute the swap.
        amountOut = router.exactInputSingle(params);
        console.log("AmountOut: %s", amountOut);
        console.log("Balance of flash loan contract %s", IERC20(toToken).balanceOf(msg.sender));
        
        // Swap using universal router execute()
        // https://docs.uniswap.org/contracts/universal-router/technical-reference
        // bytes memory commands = abi.encodePacked(bytes1(uint8(0x00))); // Swap exact input
        // bytes memory path = abi.encodePacked(fromToken, "3000", toToken);
        // bool pullTokensFromSender = true;
        // bytes[] memory inputs = new bytes[](1);
        // inputs[0] = abi.encode(msg.sender, amountIn, 0, path, pullTokensFromSender);
        // router.execute(commands, inputs, block.timestamp + 1 hours);

        console.log("######## Finished swap ########");
    }


    function getPool(address token1, address token2, uint24 fee) external view
    returns (address pool) {
        console.log("Token1: %s, Token2: %s, Fee: fee", token1, token2, fee);
        pool = IUniswapV3Factory(0x1F98431c8aD98523631AE4a59f267346ea31F984)
            // .getPool[token1][token2][fee];
            .getPool(
            token1, 
            token2, 
            fee
        );

        console.log("Pool Address %s", pool);
    }
}