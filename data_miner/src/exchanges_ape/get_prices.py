import requests
from ape import networks, Contract
from gql import gql, Client
from gql.transport.requests import RequestsHTTPTransport
import os
os.environ['WEB3_INFURA_PROJECT_ID'] = '346b7bbea8654bceb64ab5f09cfae845'


# Sushiswap router contract address
ROUTER_ADDRESS = "0xd9e1cE17f2641f24aE83637ab66a2cca9C378B9F"

# Uniswap router contract address
UNISWAP_ROUTER_ADDRESS = "0x7a250d5630B4cF539739dF2C5dAcb4c659F2488D"

# Common intermediate token (WETH)
INTERMEDIATE_TOKEN = "0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2"


def check_arbitrage_opportunity(sushiswap_price, uniswap_price, threshold):
    if sushiswap_price and uniswap_price:
        price_difference = abs(sushiswap_price - uniswap_price)
        if price_difference / min(sushiswap_price, uniswap_price) > threshold:
            return True
    return False


def main():
    # Define the arbitrage threshold (e.g., 0.005 for 0.5%)
    arbitrage_threshold = 0.005

    # Connect to the Ethereum network using Ape
    with networks.parse_network_choice("ethereum:mainnet:infura"):
        # Load the Sushiswap and Uniswap router contracts
        sushiswap_router_contract = Contract(ROUTER_ADDRESS)
        uniswap_router_contract = Contract(UNISWAP_ROUTER_ADDRESS)

        # Fetch prices for all supported token pairs and check for arbitrage opportunities
        for token_pair in get_supported_token_pairs():
            sushiswap_price = get_price(sushiswap_router_contract, token_pair)
            uniswap_price = get_price(uniswap_router_contract, token_pair)

            # Check for arbitrage opportunities
            if sushiswap_price and uniswap_price and check_arbitrage_opportunity(sushiswap_price, uniswap_price,
                                                                                 arbitrage_threshold):
                # Format prices
                formatted_sushiswap_price = sushiswap_price / 10 ** 18
                formatted_uniswap_price = uniswap_price / 10 ** 18

                # Calculate arbitrage percentage
                arbitrage_percentage = abs(formatted_sushiswap_price - formatted_uniswap_price) / min(
                    formatted_sushiswap_price, formatted_uniswap_price) * 100

                # Print token pair IDs, prices on Uniswap and Sushiswap, and arbitrage percentage
                print(f"Token Pair: {token_pair[0]} ---> {token_pair[1]}")
                print(f"Uniswap Price: {formatted_uniswap_price:.18f}")
                print(f"Sushiswap Price: {formatted_sushiswap_price:.18f}")
                print(f"Arbitrage Percentage: {arbitrage_percentage:.2f}%")
                print("------")
def get_sushiswap_pairs():
    transport = RequestsHTTPTransport(
        url="https://api.thegraph.com/subgraphs/name/sushiswap/exchange",
        verify=True,
        retries=3,
    )
    client = Client(transport=transport, fetch_schema_from_transport=True)

    query = gql(
        """
        {
            pairs(first: 100, orderBy: reserveUSD, orderDirection: desc) {
                id
                token0 {
                    id
                }
                token1 {
                    id
                }
            }
        }
        """
    )

    result = client.execute(query)
    # Convert pair IDs and token IDs to lowercase
    for pair in result["pairs"]:
        pair["id"] = pair["id"].lower()
        pair["token0"]["id"] = pair["token0"]["id"].lower()
        pair["token1"]["id"] = pair["token1"]["id"].lower()
    return result["pairs"]
def get_sushiswap_tokens():
    url = "https://7ob2ikxqn7.execute-api.us-east-1.amazonaws.com/dev/swap/assets"
    response = requests.get(url)

    if response.status_code == 200:
        data = response.json()
        # Convert token IDs to lowercase
        tokens = [{k: v.lower() if k == "id" else v for k, v in token.items()} for token in data.values()]
        return tokens
    else:
        print(f"Error: Unable to fetch tokens from SushiSwap. Status code: {response.status_code}")
        return []

def get_supported_token_pairs():
    tokens = get_sushiswap_tokens()
    pairs = get_sushiswap_pairs()

    token_pairs = []
    for pair in pairs:
        token0_id = pair["token0"]["id"]
        token1_id = pair["token1"]["id"]

        # Skip pairs with identical addresses
        if token0_id == token1_id:
            continue

        if any(token["id"] == token0_id for token in tokens) and any(token["id"] == token1_id for token in tokens):
            token_pairs.append((token0_id, token1_id))

    print("Supported token pairs:", token_pairs)
    return token_pairs



def get_price(router_contract, token_pair):
    try:
        # Use getAmountsOut() with a path through the intermediate token
        amount_in = 1 * 10**18  # 1 token, assuming 18 decimals
        path = [token_pair[0], INTERMEDIATE_TOKEN, token_pair[1]]
        amounts_out = router_contract.getAmountsOut(amount_in, path)
        return amounts_out[-1]  # Return the last element which is the amount of token B
    except Exception as e:
        return None

if __name__ == "__main__":
    main()
