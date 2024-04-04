import requests
from ape import networks, Contract
from gql import gql, Client
from gql.transport.requests import RequestsHTTPTransport
import os
import json

os.environ['WEB3_INFURA_PROJECT_ID'] = '346b7bbea8654bceb64ab5f09cfae845'

# Sushiswap router contract address
SUSHISWAP_ROUTER_ADDRESS = "0xd9e1cE17f2641f24aE83637ab66a2cca9C378B9F"
# Uniswap router contract address
UNISWAP_ROUTER_ADDRESS = "0x7a250d5630B4cF539739dF2C5dAcb4c659F2488D"
UNISWAP_FACTORY_CONTRACT = "0x5C69bEe701ef814a2B6a3EDD4B1652CB9cc5aA6f"
SUSHISWAP_FACTORY_CONTRACT = "0xC0AEe478e3658e2610c5F7A4A2E1777cE9e4f2Ac"

def check_arbitrage_opportunity(sushiswap_price, uniswap_price, threshold):
    if sushiswap_price and uniswap_price:
        price_difference = abs(sushiswap_price - uniswap_price)
        if price_difference / min(sushiswap_price, uniswap_price) > threshold:
            return True
    return False

def main():
    # Define the arbitrage threshold (e.g., 0.005 for 0.5%)
    arbitrage_threshold = 0.01

    # Connect to the Ethereum network using Ape
    with networks.parse_network_choice("ethereum:mainnet:infura"):
        # Load the Sushiswap and Uniswap router contracts
        sushiswap_router_contract = Contract(SUSHISWAP_ROUTER_ADDRESS)
        uniswap_router_contract = Contract(UNISWAP_ROUTER_ADDRESS)
        # uniswap_factory_contract = Contract(UNISWAP_FACTORY_CONTRACT)
        # sushiswap_factory_contract = Contract(SUSHISWAP_FACTORY_CONTRACT)

        # Fetch prices for all supported token pairs and check for arbitrage opportunities
        for token_pair in get_supported_token_pairs():
            print("Getting price sushiswap")
            sushiswap_price = get_price(sushiswap_router_contract, token_pair)
            # sushiswap_price = get_price_cumulative(sushiswap_factory_contract, token_pair)
            print("Getting price uniswap")
            uniswap_price = get_price(uniswap_router_contract, token_pair)
            # uniswap_price = get_price_cumulative(uniswap_factory_contract, token_pair)

            # Check for arbitrage opportunities
            if sushiswap_price and uniswap_price and check_arbitrage_opportunity(sushiswap_price, uniswap_price, arbitrage_threshold):
                # Format prices using the decimals from token1
                token1_decimals = int(token_pair["token1"]["decimals"])
                formatted_sushiswap_price = sushiswap_price / 10 ** token1_decimals
                formatted_uniswap_price = uniswap_price / 10 ** token1_decimals

                # Calculate arbitrage percentage
                arbitrage_percentage = abs(formatted_sushiswap_price - formatted_uniswap_price) / min(formatted_sushiswap_price, formatted_uniswap_price) * 100

                # Print token pair details, prices on Uniswap and Sushiswap, and arbitrage percentage
                print(f"Token Pair: {token_pair['token0']['symbol']} ({token_pair['token0']['id']}) ---> {token_pair['token1']['symbol']} ({token_pair['token1']['id']})")
                print(f"Uniswap Price: {formatted_uniswap_price:.18f}")
                print(f"Sushiswap Price: {formatted_sushiswap_price:.18f}")
                print(f"Arbitrage Percentage: {arbitrage_percentage:.2f}%")
                print(f"ReserveUSD: {token_pair['reserveUSD']}")
                print(f"ReserveETH: {token_pair['reserveETH']}")
                print(f"TrackedReserveETH: {token_pair['trackedReserveETH']}")
                print(f"Reserve0: {token_pair['reserve0']}")
                print(f"Reserve1: {token_pair['reserve1']}")
                print(f"TotalSupply: {token_pair['totalSupply']}")
                print(f"VolumeToken0: {token_pair['volumeToken0']}")
                print(f"VolumeToken1: {token_pair['volumeToken1']}")
                print("------")



def get_ethereum_token_addresses():
    url = "https://api.coingecko.com/api/v3/coins/list?include_platform=true"
    response = requests.get(url)
    data = response.json()

    ethereum_token_addresses = set()
    for coin in data:
        if 'ethereum' in coin['platforms'] and coin['platforms']['ethereum']:
            ethereum_token_addresses.add(coin['platforms']['ethereum'].lower())

    return ethereum_token_addresses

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
            pairs(first: 500, orderBy: reserveUSD, orderDirection: desc) {
                id
                token0 {
                    id
                    symbol
                    decimals
                }
                token1 {
                    id
                    symbol
                    decimals
                }
                reserveETH
    			trackedReserveETH
                reserveUSD
                reserve0
                reserve1
                totalSupply
                volumeToken0
                volumeToken1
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

def get_uniswap_pairs():
    transport = RequestsHTTPTransport(
        url="https://api.thegraph.com/subgraphs/name/uniswap/uniswap-v2",
        verify=True,
        retries=3,
    )
    client = Client(transport=transport, fetch_schema_from_transport=True)

    query = gql(
        """
        {
            pairs(first: 500, orderBy: reserveUSD, orderDirection: desc) {
                id
                token0 {
                    id
                    symbol
                    decimals
                }
                token1 {
                    id
                    symbol
                    decimals
                }
                reserveUSD
                reserve0
                reserve1
                totalSupply
                volumeToken0
                volumeToken1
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
    sushiswap_tokens = get_sushiswap_tokens()
    sushiswap_pairs = get_sushiswap_pairs()
    uniswap_pairs = get_uniswap_pairs()
    ethereum_token_addresses = get_ethereum_token_addresses()

    # Convert pairs to a set of tuples (token0_id, token1_id) for intersection
    sushiswap_pair_tuples = {(pair["token0"]["id"], pair["token1"]["id"]) for pair in sushiswap_pairs}
    uniswap_pair_tuples = {(pair["token0"]["id"], pair["token1"]["id"]) for pair in uniswap_pairs}
    common_pair_tuples = sushiswap_pair_tuples & uniswap_pair_tuples

    # Filter pairs that are in the intersection based on token IDs
    combined_pairs = [pair for pair in sushiswap_pairs + uniswap_pairs if (pair["token0"]["id"], pair["token1"]["id"]) in common_pair_tuples]

    # Deduplicate combined_pairs based on token IDs
    combined_pairs = {(pair['token0']['id'], pair['token1']['id']): pair for pair in combined_pairs}.values()

    # # Filter pairs that are in the intersection based on token IDs
    # combined_pairs = [pair for pair in sushiswap_pairs + uniswap_pairs if (pair["token0"]["id"], pair["token1"]["id"]) in common_pair_tuples]

    supported_token_pairs = []
    for pair in combined_pairs:
        token0_id = pair["token0"]["id"]
        token1_id = pair["token1"]["id"]

        # Skip pairs with identical addresses
        if token0_id == token1_id:
            continue

        # Check if both tokens are in the Ethereum token list
        if token0_id in ethereum_token_addresses and token1_id in ethereum_token_addresses:
            supported_token_pairs.append(pair)

        # # Check if both tokens are in the SushiSwap token list
        # if any(token["id"] == token0_id for token in sushiswap_tokens) and any(token["id"] == token1_id for token in sushiswap_tokens):
        #     supported_token_pairs.append(pair)
        #


    print("Supported token pairs:", supported_token_pairs)
    print("# token pairs:", len(supported_token_pairs))

    return supported_token_pairs


def get_price(router_contract, token_pair):
    try:
        # Use getAmountsOut() with a direct path from token A to token B
        token0_decimals = int(token_pair["token0"]["decimals"])  # Convert to integer
        amount_in = 1 * 10 ** token0_decimals  # 1 token, using the decimals from token0
        path = [token_pair["token0"]["id"], token_pair["token1"]["id"]]
        amounts_out = router_contract.getAmountsOut(amount_in, path)
        return amounts_out[-1]  # Return the last element which is the amount of token B
    except Exception as e:
        print(e)

def get_price_cumulative(factory_contract, token_pair):
    try:
        # Retrieve using Pair contract
        token0 = token_pair['token0']['id']
        token1 = token_pair['token1']['id']
        print(f"Token0: {token0}. Token1: {token1}")
        pair_address = factory_contract.getPair(token0, token1)
        if pair_address == "0x0000000000000000000000000000000000000000":
            return 0
        pair_contract = Contract(pair_address)
        print(f"Printing kLast for pair address {pair_address}")
        print("kLast", pair_contract.kLast())
        print("price0CumulativeLast", pair_contract.price0CumulativeLast())
        print("price1CumulativeLast", pair_contract.price1CumulativeLast())
        print("getReserves", pair_contract.getReserves())

        # Fetch decimals for each token
        decimals0 = token_pair['token0']['decimals']
        decimals1 = token_pair['token1']['decimals']

        # Adjust reserves for decimals
        adjusted_reserve0 = pair_contract.price0CumulativeLast() / (10**int(decimals0))
        adjusted_reserve1 = pair_contract.price1CumulativeLast() / (10**int(decimals1))

        # Calculate adjusted price for Token0 in terms of Token1
        if adjusted_reserve1 > 0:
            price0_in_terms_of_1 = adjusted_reserve0 / adjusted_reserve1
        else:
            price0_in_terms_of_1 = "Infinite or Undefined"

        # Calculate adjusted price for Token1 in terms of Token0
        if adjusted_reserve0 > 0:
            price1_in_terms_of_0 = adjusted_reserve1 / adjusted_reserve0
        else:
            price1_in_terms_of_0 = "Infinite or Undefined"

        print(f"Price of 1 {token_pair['token0']['symbol']} in {token_pair['token1']['symbol']}: {price1_in_terms_of_0}")
        print(f"Price of 1 {token_pair['token1']['symbol']} in {token_pair['token0']['symbol']}: {price0_in_terms_of_1}")

        return pair_contract.kLast()
    except Exception as e:
        print(e)


if __name__ == "__main__":
    main()
