import aiohttp
import asyncio
from collections import deque
from decimal import Decimal, getcontext

# Set the precision for Decimal operations
getcontext().prec = 28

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
            await asyncio.sleep(.1)


async def process_transactions(session, api_key, network, transaction_queue):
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
                response_json = await response.json()
                if 'result' in response_json:
                    print_transaction_details(response_json['result'])
                elif 'error' in response_json:
                    print(f"Error fetching transaction details: {response_json['error']}")
                else:
                    print("Unexpected response structure:", response_json)
        await asyncio.sleep(0.01)


def print_transaction_details(tx):
    wei_to_ether = Decimal('1000000000000000000')  # 1 Ether = 10^18 Wei

    # Extracting the transaction details
    tx_hash = tx.get('hash', 'N/A')
    sender = tx.get('from', 'N/A')
    receiver = tx.get('to', 'N/A')
    value_wei = Decimal(int(tx.get('value', '0x0'), 16))  # Convert hex to int then to Decimal
    value_ether = value_wei / wei_to_ether
    gas = Decimal(int(tx.get('gas', '0x0'), 16))
    max_fee_per_gas_wei = Decimal(int(tx.get('maxFeePerGas', '0x0'), 16))
    max_fee_per_gas_ether = max_fee_per_gas_wei / wei_to_ether
    max_priority_fee_per_gas_wei = Decimal(int(tx.get('maxPriorityFeePerGas', '0x0'), 16))
    max_priority_fee_per_gas_ether = max_priority_fee_per_gas_wei / wei_to_ether
    input_data = tx.get('input', 'N/A')

    # Calculating the total max fees
    total_max_fee_wei = max_fee_per_gas_wei * gas
    total_max_fee_ether = total_max_fee_wei / wei_to_ether

    # Display the details
    print(f"Transaction Hash: {tx_hash}")
    print(f"From: {sender}")
    print(f"To: {receiver}")
    print(f"Value: {value_ether:.18f} ETH")
    print(f"Gas Limit: {gas}")
    print(f"Max Fee Per Gas: {max_fee_per_gas_ether:.18f} ETH")
    print(f"Max Priority Fee Per Gas: {max_priority_fee_per_gas_ether:.18f} ETH")
    print(f"Total Maximum Fee: {total_max_fee_ether:.18f} ETH")
    print(f"Input Data: {input_data}")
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
