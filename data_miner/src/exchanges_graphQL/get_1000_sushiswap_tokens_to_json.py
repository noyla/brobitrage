import requests
import json

def get_sushiswap_tokens():
    url = "https://7ob2ikxqn7.execute-api.us-east-1.amazonaws.com/dev/swap/assets"
    response = requests.get(url)
    if response.status_code == 200:
        tokens = response.json()
        return tokens
    else:
        print(f"Error: Unable to fetch tokens from SushiSwap. Status code: {response.status_code}")
        return None

def save_tokens_to_json(tokens, filename):
    with open(filename, 'w') as file:
        json.dump(tokens, file, indent=4)

if __name__ == "__main__":
    tokens = get_sushiswap_tokens()
    if tokens:
        save_tokens_to_json(tokens, 'sushiswap_tokens.json')
        print("Tokens saved to sushiswap_tokens.json")
