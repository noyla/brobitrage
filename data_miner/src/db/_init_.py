from src.db.database_wrapper import PostgresClient

"""
This is a sample script to demonstrate how to use the database wrapper.

# Add exchange names with symbols
client.add_exchange_name('exchange_1', 'Exchange One', 'EX1')
client.add_exchange_name('exchange_2', 'Exchange Two', 'EX2')

# Add token names with symbols
client.add_token_name('token_1', 'Token One', 'TK1')
client.add_token_name('token_2', 'Token Two', 'TK2')

# Add a cross-exchange entry
client.add_cross_exchange_entry('exchange_1', 1.5, 'exchange_2', 1.3, 'token_1', 1640000000000)
cross_exchange_data = client.get_cross_exchange_data()

for row in cross_exchange_data:
    print(row)  # This will print each enriched row from the database
"""

client = PostgresClient('mydatabase', 'myuser', 'mypassword', 'localhost')