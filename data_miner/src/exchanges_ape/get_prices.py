import requests
from web3 import Web3
from ape import networks
import ast


# Sushiswap router contract address
ROUTER_ADDRESS = "0xd9e1cE17f2641f24aE83637ab66a2cca9C378B9F"

def main():
    # Connect to the Ethereum network using Web3 and Infura
    w3 = Web3(Web3.HTTPProvider('https://mainnet.infura.io/v3/346b7bbea8654bceb64ab5f09cfae845'))

    # Load the Sushiswap router contract
    router_contract = w3.eth.contract(address=Web3.to_checksum_address(ROUTER_ADDRESS))

    # Fetch and print prices for all supported token pairs
    for token_pair in get_supported_token_pairs():
        print(token_pair)
        price = get_price(router_contract, token_pair)
        print(f"Price for {token_pair}: {price}")



def get_sushiswap_tokens():
    url = "https://7ob2ikxqn7.execute-api.us-east-1.amazonaws.com/dev/swap/assets"
    response = requests.get(url)

    if response.status_code == 200:
        data = response.json()
        tokens = list(data.values())  # Get a list of token dictionaries
        return tokens
    else:
        print(f"Error: Unable to fetch tokens from SushiSwap. Status code: {response.status_code}")
        return []


def get_supported_token_pairs():
    tokens = get_sushiswap_tokens()
    token_pairs = []
    for token in tokens:
        for pair_token in tokens:
            if token != pair_token:
                token_pairs.append((token['symbol'], pair_token['symbol']))
    return token_pairs

def get_price(router_contract, token_pair):
    # Example using getAmountsOut() to get the price of token_pair
    amount_in = 1 * 10**18  # 1 token, assuming 18 decimals
    path = [token_pair[0], token_pair[1]]  # Path from token A to token B
    amounts_out = router_contract.functions.getAmountsOut(amount_in, path).call()
    price = amounts_out[-1] / 10**18  # Convert to human-readable format, assuming 18 decimals
    return price

if __name__ == "__main__":
    main()
