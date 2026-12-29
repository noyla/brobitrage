// SPDX-License-Identifier: UNLICENSED
pragma solidity ^0.8.4;

// Test-only contracts used by test/Security.js.
import { IERC20 } from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import { ERC20 } from "@openzeppelin/contracts/token/ERC20/ERC20.sol";

interface IMockRecipient {
    function receiveFlashLoan(address[] memory, uint256[] memory, uint256[] memory, bytes memory) external;
}

// Same access model as the Balancer V2 vault: anyone may call, naming any recipient. No fee.
contract MockVault {
    function flashLoan(address recipient, address[] memory tokens, uint256[] memory amounts, 
                       bytes memory userData) external {
        uint256[] memory fees = new uint256[](tokens.length);
        uint256[] memory balances = new uint256[](tokens.length);
        for (uint i = 0; i < tokens.length; i++) {
            balances[i] = IERC20(tokens[i]).balanceOf(address(this));
            IERC20(tokens[i]).transfer(recipient, amounts[i]);
        }
        IMockRecipient(recipient).receiveFlashLoan(tokens, amounts, fees, userData);
        for (uint i = 0; i < tokens.length; i++) {
            require(IERC20(tokens[i]).balanceOf(address(this)) >= balances[i], "Loan not repaid");
        }
    }
}

contract MockToken is ERC20 {
    constructor(uint256 supply) ERC20("Mock", "MOCK") {
        _mint(msg.sender, supply);
    }
}
