import requests
from ape import networks, Contract

# Sushiswap router contract address
ROUTER_ADDRESS = "0xd9e1cE17f2641f24aE83637ab66a2cca9C378B9F"

# Common intermediate token (WETH)
INTERMEDIATE_TOKEN = "0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2"

def main():
    # Connect to the Ethereum network using Ape
    with networks.parse_network_choice("ethereum:mainnet:infura"):
        # Load the Sushiswap router contract
        router_contract = Contract(ROUTER_ADDRESS)

        # Fetch and print prices for all supported token pairs
        for token_pair in get_supported_token_pairs():
            price = get_price(router_contract, token_pair)
            if price:
                # Format the price with 18 decimal places and convert to a floating-point number
                formatted_price = price / 10**18
                print(f"1 {token_pair[0]} is equal to {formatted_price:.18f} {token_pair[1]}")
            else:
                print(f"Price for {token_pair[0]} -> {token_pair[1]}: Not available")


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
            if token['id'] != pair_token['id']:
                token_pairs.append((token['id'], pair_token['id']))
    return token_pairs

def get_price(router_contract, token_pair):
    try:
        # Use getAmountsOut() with a path through the intermediate token
        amount_in = 1 * 10**18  # 1 token, assuming 18 decimals
        path = [token_pair[0], INTERMEDIATE_TOKEN, token_pair[1]]
        amounts_out = router_contract.getAmountsOut(amount_in, path)
        return amounts_out[-1]  # Return the last element which is the amount of token B
    except Exception as e:
        print(f"Error getting price for {token_pair}: {e}")
        return None

if __name__ == "__main__":
    main()
