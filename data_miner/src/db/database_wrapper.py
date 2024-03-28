from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from data_miner.src.db.models.cross_exchange import CrossExchange
from data_miner.src.db.models.exchange_names import ExchangeNames
from data_miner.src.db.models.token_names import TokenNames

Base = declarative_base()


class PostgresClient:
    def __init__(self, dbname, user, password, host):
        self.engine = create_engine(f'postgresql+psycopg2://{user}:{password}@{host}/{dbname}')
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)

    def add_cross_exchange_entry(self, higher_exchange_id, higher_exchange_ratio, lower_exchange_id,
                                 lower_exchange_ratio, token_id):
        gross_revenue_pct = (higher_exchange_ratio - lower_exchange_ratio) / lower_exchange_ratio * 100
        gross_profit_pct = gross_revenue_pct * 0.9  # Adjust this formula as per your requirement

        with self.Session() as session:
            cross_exchange_entry = CrossExchange(higher_exchange_id=higher_exchange_id,
                                                 higher_exchange_ratio=higher_exchange_ratio,
                                                 lower_exchange_id=lower_exchange_id,
                                                 lower_exchange_ratio=lower_exchange_ratio,
                                                 token_id=token_id,
                                                 gross_revenue_pct=gross_revenue_pct, gross_profit_pct=gross_profit_pct)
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

    def get_cross_exchange_data(self):
        with self.Session() as session:
            return session.query(CrossExchange, ExchangeNames, TokenNames). \
                outerjoin(ExchangeNames, CrossExchange.higher_exchange_id == ExchangeNames.exchange_id). \
                outerjoin(TokenNames, CrossExchange.token_id == TokenNames.token_id).all()
