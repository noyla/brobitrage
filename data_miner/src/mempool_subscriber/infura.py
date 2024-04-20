import asyncio
import json
import requests
from web3 import Web3
from websockets import connect

key = '8e65907fee914f52a86c1915e5eb6cf1'

infura_ws_url = f'wss://mainnet.infura.io/ws/v3/{key}'
infura_http_url = f'https://mainnet.infura.io/v3/{key}'
web3 = Web3(Web3.HTTPProvider(infura_http_url))


async def get_event():
    async with connect(infura_ws_url) as ws:
        await ws.send('{"jsonrpc": "2.0", "id": 1, "method": "eth_subscribe", "params": ["newPendingTransactions"]}')
        subscription_response = await ws.recv()
        print(subscription_response)

        while True:
            try:
                message = await asyncio.wait_for(ws.recv(), timeout=15)
                response = json.loads(message)
                txHash = response['params']['result']
                print(txHash)
                pass
            except Exception as e:
                print(e)


if __name__ == "__main__":
    loop = asyncio.get_event_loop()
    while True:
        loop.run_until_complete(get_event())
