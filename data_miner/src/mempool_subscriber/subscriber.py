import asyncio
import json
import os

import aiohttp

from infura import get_event
from collections import deque
from chainbase import process_transactions

# Since we need to use hardcoded addresses for now:


class UniqueTransactionQueue:
    def __init__(self):
        self.queue = deque()
        self.seen = set()

    def add_transaction(self, transaction_id):
        if transaction_id not in self.seen:
            self.queue.append(transaction_id)
            self.seen.add(transaction_id)

    def popleft(self):
        if self.queue:
            next_transaction = self.queue.popleft()
            return next_transaction
        return None

    def size(self):
        return len(self.queue)

    def __bool__(self):
        return bool(self.queue)

    def __len__(self):
        return len(self.queue)


def get_ids_from_json(json_file_path):
    with open(json_file_path, 'r') as file:
        data = json.load(file)
        ids = [value['id'] for value in data.values()]
        return ids


# The main coroutine that will start both the get_event and process_transactions coroutines
async def main():
    chain_base_api_key = os.environ['CHAINBASE_API_KEY']
    chain_base_network = 'ethereum-mainnet'
    addresses = get_ids_from_json('../exchanges_graphQL/sushiswap_tokens.json')
    queue = UniqueTransactionQueue()

    async with aiohttp.ClientSession() as session:
        # Start the get_event coroutine with the hardcoded addresses and the queue
        get_event_task = asyncio.create_task(get_event(addresses, queue))
        # Start the process_transactions coroutine with the queue
        process_transactions_task = asyncio.create_task(process_transactions(session,
                                                                             chain_base_api_key,
                                                                             chain_base_network,
                                                                             queue))
        # Run both tasks concurrently within the session context
        await asyncio.gather(get_event_task, process_transactions_task)

if __name__ == "__main__":
    asyncio.run(main())
