from sqlalchemy import Column, String

from data_miner.src.db.database_wrapper import Base


class ExchangeNames(Base):
    __tablename__ = 'exchange_names'
    exchange_id = Column(String, primary_key=True)
    exchange_name = Column(String)
    exchange_symbol = Column(String)