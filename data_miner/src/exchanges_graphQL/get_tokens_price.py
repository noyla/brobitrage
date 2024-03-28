import json
from gql import gql, Client
from gql.transport.requests import RequestsHTTPTransport

class ExchangeClient:
    def __init__(self, name, url):
        self.name = name
        self.url = url
        self.transport = RequestsHTTPTransport(url=self.url, use_json=True)
        self.client = Client(transport=self.transport, fetch_schema_from_transport=True)

    def query_tokens(self, token_ids):
        # Construct the GraphQL query with multiple token IDs
        ids_string = ', '.join(f'"{token_id}"' for token_id in token_ids)
        tokens_query = gql(f'''
            query {{
                tokens(where: {{id_in: [{ids_string}]}}) {{
                    id
                    name
                    symbol
                    decimals
                    derivedETH
                }}
            }}
        ''')
        return self.client.execute(tokens_query)

def load_tokens_from_json(file_path, max_tokens=None):
    with open(file_path, 'r') as file:
        tokens = json.load(file)
        # Convert token IDs to lowercase
        tokens = {key.lower(): value for key, value in tokens.items()}
        if max_tokens is not None:
            tokens = dict(list(tokens.items())[:max_tokens])
        return tokens

def find_arbitrage_opportunities(exchange_results):
    # Compare prices between exchanges_graphQL and find arbitrage opportunities
    arbitrage_opportunities = []
    exchange_names = list(exchange_results.keys())
    if len(exchange_names) < 2:
        return arbitrage_opportunities  # Not enough data for arbitrage

    exchange1 = exchange_names[0]
    exchange2 = exchange_names[1]

    for token_id in exchange_results[exchange1]:
        if token_id in exchange_results[exchange2]:
            price1 = exchange_results[exchange1][token_id]['derivedETH']
            price2 = exchange_results[exchange2][token_id]['derivedETH']
            price_diff = abs(price1 - price2)
            if price_diff > 0.001:  # Arbitrage threshold (can be adjusted)
                arbitrage_opportunities.append({
                    'token_id': token_id,
                    'price_diff': price_diff,
                    'exchanges_graphQL': [exchange_results[exchange1][token_id]['exchange'], exchange_results[exchange2][token_id]['exchange']],
                    'prices': [price1, price2]
                })
    return arbitrage_opportunities



# Example usage
if __name__ == "__main__":
    exchanges = [
        ExchangeClient("sushiswap", "https://api.thegraph.com/subgraphs/name/sushiswap/exchange"),
        ExchangeClient("uniswap", "https://api.thegraph.com/subgraphs/name/uniswap/uniswap-v2")
        # Add more exchanges_graphQL as needed
    ]

    tokens = load_tokens_from_json('sushiswap_tokens.json', max_tokens=100)  # Adjust the path and max_tokens as needed
    token_ids = list(tokens.keys())

    exchange_results = {}
    for exchange in exchanges:
        try:
            result = exchange.query_tokens(token_ids)
            exchange_results[exchange.name] = {token['id']: {'derivedETH': float(token['derivedETH']), 'exchange': exchange.name} for token in result['tokens']}
        except Exception as e:
            print(f"Error querying {exchange.name}: {e}")

    arbitrage_opportunities = find_arbitrage_opportunities(exchange_results)
    print("Arbitrage Opportunities:")
    for opportunity in arbitrage_opportunities:
        print(opportunity)
