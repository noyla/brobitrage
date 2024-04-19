import aiohttp
import asyncio
from collections import deque

transaction_queue = deque()


async def fetch_new_transactions(session, api_key, network):
    url = f'https://{network}.s.chainbase.online/v1/{api_key}'
    payload = {
        "jsonrpc": "2.0",
        "method": "eth_newPendingTransactionFilter",
        "params": [],
        "id": 1
    }
    async with session.post(url, json=payload) as response:
        filter_id = (await response.json())['result']
        while True:
            payload = {
                "jsonrpc": "2.0",
                "method": "eth_getFilterChanges",
                "params": [filter_id],
                "id": 1
            }
            async with session.post(url, json=payload) as response:
                transactions = (await response.json())['result']
                for tx_hash in transactions:
                    transaction_queue.append(tx_hash)
            await asyncio.sleep(2)


async def process_transactions(session, api_key, network):
    url = f'https://{network}.s.chainbase.online/v1/{api_key}'
    while True:
        if transaction_queue:
            tx_hash = transaction_queue.popleft()
            payload = {
                "jsonrpc": "2.0",
                "method": "eth_getTransactionByHash",
                "params": [tx_hash],
                "id": 1
            }
            async with session.post(url, json=payload) as response:
                transaction_details = await response.json()
                print_transaction_details(transaction_details['result'])
        await asyncio.sleep(1)


def print_transaction_details(tx):
    print(f"Transaction Hash: {tx.get('hash', 'N/A')}")
    print(f"From: {tx.get('from', 'N/A')}")
    print(f"To: {tx.get('to', 'N/A')}")
    print(f"Value: {int(tx.get('value', '0x0'), 16) / 1e18} ETH")  # Convert from Wei to ETH
    print(f"Gas: {int(tx.get('gas', '0x0'), 16)}")
    print(f"Gas Price: {int(tx.get('gasPrice', '0x0'), 16)} Wei" if 'gasPrice' in tx else "N/A")
    print(f"Max Fee Per Gas: {int(tx.get('maxFeePerGas', '0x0'), 16)} Wei" if 'maxFeePerGas' in tx else "N/A")
    print(
        f"Max Priority Fee Per Gas: {int(tx.get('maxPriorityFeePerGas', '0x0'), 16)} Wei" if 'maxPriorityFeePerGas' in tx else "N/A")
    print(f"Input Data: {tx.get('input', 'N/A')}")
    print("-" * 40)


async def main(api_key, network):
    async with aiohttp.ClientSession() as session:
        task1 = fetch_new_transactions(session, api_key, network)
        task2 = process_transactions(session, api_key, network)
        await asyncio.gather(task1, task2)


if __name__ == "__main__":
    api_key = '2fKHzc3WisZlqBKJUPZ7ELIoO6V'  # Replace with your actual API key
    network = 'ethereum-mainnet'  # Example network
    asyncio.run(main(api_key, network))
