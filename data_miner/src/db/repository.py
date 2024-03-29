from sqlalchemy import create_engine, and_
from sqlalchemy.orm import sessionmaker

from data_miner.src.db.base import Base
from data_miner.src.db.models.cross_exchange import CrossExchange
from data_miner.src.db.models.exchange_names import ExchangeNames
from data_miner.src.db.models.token_names import TokenNames
from data_miner.src.db.models.token_pairs import TokenNPairs


class PostgresClient:
    def __init__(self, dbname, user, password, host):
        self.engine = create_engine(f'postgresql+psycopg2://{user}:{password}@{host}/{dbname}')
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)

    def add_cross_exchange_entry(self, higher_exchange_id, higher_exchange_ratio, lower_exchange_id,
                                 lower_exchange_ratio, pool_id_higher, pool_id_lower,
                                 gross_revenue_pct, gross_profit_pct):

        with self.Session() as session:
            cross_exchange_entry = CrossExchange(higher_exchange_id=higher_exchange_id,
                                                 higher_exchange_ratio=higher_exchange_ratio,
                                                 lower_exchange_id=lower_exchange_id,
                                                 lower_exchange_ratio=lower_exchange_ratio,
                                                 pool_id_higher=pool_id_higher,
                                                 pool_id_lower=pool_id_lower,
                                                 gross_revenue_pct=gross_revenue_pct,
                                                 gross_profit_pct=gross_profit_pct)
            session.add(cross_exchange_entry)
            session.commit()

    def add_exchange_name(self, exchange_id, exchange_name, exchange_symbol):
        with self.Session() as session:
            exchange_name_entry = ExchangeNames(exchange_id=exchange_id, exchange_name=exchange_name,
                                                exchange_symbol=exchange_symbol)
            session.add(exchange_name_entry)
            session.commit()

    def add_token_name(self, token_id, token_name, token_symbol):
        with self.Session() as session:
            token_name_entry = TokenNames(token_id=token_id, token_name=token_name, token_symbol=token_symbol)
            session.add(token_name_entry)
            session.commit()

    def get_cross_exchange_data(self, start_date=None, end_date=None):
        with self.Session() as session:
            query = session.query(CrossExchange, ExchangeNames, TokenNPairs)\
                .join(ExchangeNames, CrossExchange.higher_exchange_id == ExchangeNames.exchange_id)\
                .join(TokenNPairs, CrossExchange.pool_id_higher == TokenNPairs.pool_id)

            if start_date and end_date:
                query = query.filter(and_(CrossExchange.discovery_timestamp >= start_date,
                                          CrossExchange.discovery_timestamp <= end_date))

            return query.all()
