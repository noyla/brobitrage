from data_miner.src.db.database_wrapper import PostgresClient


client = PostgresClient('mydatabase', 'myuser', 'mypassword', 'localhost')


#This is a sample script to demonstrate how to use the database wrapper.

"""
# Add exchange names with symbols
client.add_exchange_name('exchange_1', 'Exchange One', 'EX1')
client.add_exchange_name('exchange_2', 'Exchange Two', 'EX2')

# Add token names with symbols
client.add_token_name('token_1', 'Token One', 'TK1')
client.add_token_name('token_2', 'Token Two', 'TK2')
#
# Add a cross-exchange entry
# client.add_cross_exchange_entry('exchange_1', 1.5, 'exchange_2', 1.3, 'token_1', 1640000000000)
cross_exchange_data = client.get_cross_exchange_data()

for row in cross_exchange_data:
    cross_exchange, exchange_name, token_name = row

    print(f"Cross Exchange Data: Higher Exchange ID: {cross_exchange.higher_exchange_id}, "
          f"Higher Exchange Ratio: {cross_exchange.higher_exchange_ratio}, "
          f"Lower Exchange ID: {cross_exchange.lower_exchange_id}, "
          f"Lower Exchange Ratio: {cross_exchange.lower_exchange_ratio}, "
          f"Token ID: {cross_exchange.token_id}, "
          f"Discovery Timestamp: {cross_exchange.discovery_timestamp}, "
          f"Gross Revenue Pct: {cross_exchange.gross_revenue_pct}, "
          f"Gross Profit Pct: {cross_exchange.gross_profit_pct}")

    if exchange_name is not None:
        print(f"Exchange Name: {exchange_name.exchange_name}, Exchange Symbol: {exchange_name.exchange_symbol}")

    if token_name is not None:
        print(f"Token Name: {token_name.token_name}, Token Symbol: {token_name.token_symbol}")

    print("-----")
"""