import asyncio
import json
import os
import requests
from web3 import Web3
from websockets import connect
from collections import deque

key = os.environ['WEB3_INFURA_PROJECT_ID']

infura_ws_url = f'wss://mainnet.infura.io/ws/v3/{key}'
infura_http_url = f'https://mainnet.infura.io/v3/{key}'
web3 = Web3(Web3.HTTPProvider(infura_http_url))


async def get_event(addresses, transaction_queue):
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
                    transaction_queue.add_transaction(transaction["transactionHash"])
                    # print(transaction['transactionHash'])
                pass
            except Exception as e:
                print(e)
