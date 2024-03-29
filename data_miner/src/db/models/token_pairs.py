from sqlalchemy import Column, String, ForeignKey, Float, DateTime
from data_miner.src.db.base import Base
from sqlalchemy.sql import func


class TokenNPairs(Base):
    __tablename__ = 'token_pairs'
    token_id_0 = Column(String, ForeignKey('token_names.token_id'), primary_key=True)
    token_id_1 = Column(String, ForeignKey('token_names.token_id'), primary_key=True)
    exchange_id = Column(String, ForeignKey('exchange_names.exchange_id'), primary_key=True)
    pool_id = Column(String, primary_key=True)
    ratio = Column(Float)
    last_updated = Column(DateTime(timezone=True), default=func.now())
