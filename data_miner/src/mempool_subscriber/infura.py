import asyncio
import json
import requests
from web3 import Web3
from websockets import connect
from collections import deque

key = '8e65907fee914f52a86c1915e5eb6cf1'

infura_ws_url = f'wss://mainnet.infura.io/ws/v3/{key}'
infura_http_url = f'https://mainnet.infura.io/v3/{key}'
web3 = Web3(Web3.HTTPProvider(infura_http_url))


class UniqueTransactionQueue:
    def __init__(self):
        self.queue = deque()
        self.seen = set()

    def add_transaction(self, transaction):
        transaction_id = transaction['transactionHash']
        if transaction_id not in self.seen:
            self.queue.append(transaction)
            self.seen.add(transaction_id)

    def get_next_transaction(self):
        if self.queue:
            next_transaction = self.queue.popleft()
            return next_transaction
        return None

    def size(self):
        return len(self.queue)


def get_ids_from_json(json_file_path):
    try:
        with open(json_file_path, 'r') as file:
            data = json.load(file)
            ids = [value['id'] for value in data.values()]
            return ids
    except FileNotFoundError:
        print("File not found.")
        return []
    except json.JSONDecodeError:
        print("Error decoding JSON.")
        return []
    except KeyError:
        print("Missing expected keys in JSON data.")
        return []
    except Exception as e:
        print(f"An error occurred: {str(e)}")
        return []


async def get_event():
    async with connect(infura_ws_url, ping_timeout=100, ping_interval=1E+1000) as ws:
        # Subscribe to logs from multiple Uniswap router addresses
        msg = json.dumps({
            "jsonrpc": "2.0",
            "id": 1,
            "method": "eth_subscribe",
            "params": ["logs", {"address": addresses}]
        })
        await ws.send(msg)
        subscription_response = await ws.recv()
        print(subscription_response)

        while True:
            try:
                message = await asyncio.wait_for(ws.recv(), timeout=1E+10)
                response = json.loads(message)
                if 'params' in response and 'result' in response['params']:
                    transaction = response['params']['result']
                    transaction_queue.add_transaction(transaction)
                    # print(transaction['transactionHash'])
                pass
            except Exception as e:
                print(e)


if __name__ == "__main__":
    transaction_queue = UniqueTransactionQueue()
    addresses = get_ids_from_json("../../src/exchanges_graphQL/sushiswap_tokens.json")[:2]
    loop = asyncio.get_event_loop()
    try:
        while True:
            loop.run_until_complete(get_event())

    except KeyboardInterrupt:
        print(transaction_queue.size())
