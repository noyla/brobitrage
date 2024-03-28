from sqlalchemy import create_engine, Column, Integer, String, Float, DateTime
from sqlalchemy.sql import func
from sqlalchemy.orm import declarative_base, sessionmaker

Base = declarative_base()


class CrossExchange(Base):
    class CrossExchange(Base):
        __tablename__ = 'cross_exchange'
        id = Column(Integer, primary_key=True)
        higher_exchange_id = Column(String)
        higher_exchange_ratio = Column(Float)
        lower_exchange_id = Column(String)
        lower_exchange_ratio = Column(Float)
        token_id = Column(String)
        discovery_timestamp = Column(DateTime(timezone=True), default=func.now())
        gross_revenue_pct = Column(Float)
        gross_profit_pct = Column(Float)

class ExchangeNames(Base):
    __tablename__ = 'exchange_names'
    exchange_id = Column(String, primary_key=True)
    exchange_name = Column(String)
    exchange_symbol = Column(String)


class TokenNames(Base):
    __tablename__ = 'token_names'
    token_id = Column(String, primary_key=True)
    token_name = Column(String)
    token_symbol = Column(String)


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
