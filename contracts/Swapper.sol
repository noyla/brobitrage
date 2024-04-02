// SPDX-License-Identifier: UNLICENSED
pragma solidity ^0.8.4;

import { IUniswapV2Router02} from "@uniswap/v2-periphery/contracts/interfaces/IUniswapV2Router02.sol";
import { IERC20 } from "@uniswap/v2-periphery/contracts/interfaces/IERC20.sol";
import "@uniswap/lib/contracts/libraries/TransferHelper.sol";
import "@openzeppelin/contracts/utils/ReentrancyGuard.sol";
import "./Ownable.sol";
import "./Consts.sol";
import "hardhat/console.sol";

error SwapFailed(address fromToken, address toToken);

interface ISwapper {
    function swap(Consts.Exchanges exchange, address, address, uint256) external returns (uint256 amountOut);
}

contract Swapper is ISwapper, ReentrancyGuard, Ownable {
    // Swap Router
    IUniswapV2Router02 public immutable uniswapRouter;
    IUniswapV2Router02 public immutable sushiswapRouter;
    
    constructor(address _uniswapRouterAddress, address _sushiswapRouterAddress) {
        uniswapRouter = IUniswapV2Router02(_uniswapRouterAddress);
        sushiswapRouter = IUniswapV2Router02(_sushiswapRouterAddress);
    }

    function swap(Consts.Exchanges exchange, address fromToken, address toToken, uint256 amountIn) external nonReentrant 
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

        // Set the correct swap router
        IUniswapV2Router02 router = setSwapRouter(exchange);

        // Approve the router to spend the source token to swap.
        TransferHelper.safeApprove(fromToken, address(router), amountIn);
        console.log("AmountIn to swap %s", amountIn);
        console.log("fromToken %s", fromToken);
        console.log("toToken %s", toToken);
        console.log("msg.sender: %s", msg.sender);
        
        // V2 Router
        address[] memory path = new address[](2);
        path[0] = fromToken;
        path[1] = toToken;
        
        //TODO: Currently set amountOutMin to 0. In production, 
        //      use an oracle or other data source to choose a safer value.
        uint[] memory amountsOut;
        if (fromToken == uniswapRouter.WETH()) {
            // When swapping WETH we use swapExactETHForTokens
            // amountsOut = router.swapExactETHForTokens{value: amountIn}
            //         (0, path, msg.sender, block.timestamp + 1 hours);
            amountsOut = router.swapExactTokensForTokens(amountIn, 1, path, msg.sender, 
                                                                block.timestamp + 1 hours);

        } else {
            amountsOut = router.swapExactTokensForTokens(amountIn, 1, path, msg.sender, 
                                                                block.timestamp + 1 hours);
        }

        amountOut = amountsOut[1];
        console.log("AmountsOut: fromToken -> %s, totoken -> %s", amountsOut[0], amountsOut[1]);
        console.log("Balance of output token %s", IERC20(toToken).balanceOf(msg.sender));
        if (amountOut == 0) {
            console.log("######## Failed to Swap from token %s to %s with amount %s ########",
                fromToken, toToken, amountOut);
            revert SwapFailed({
                fromToken: fromToken, 
                toToken: toToken
            });
        }
        console.log("######## Finished swap ########");
    }

    function setSwapRouter(Consts.Exchanges exchange) private view 
     returns (IUniswapV2Router02 router) {
        if (exchange == Consts.Exchanges.UNISWAP) {
            router = uniswapRouter;
        } else if (exchange == Consts.Exchanges.SUSHISWAP) {
            router = sushiswapRouter;
        }
    }
}