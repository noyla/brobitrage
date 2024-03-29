from sqlalchemy import Column, String, ForeignKey, Float, DateTime
from data_miner.src.db.base import Base
from sqlalchemy.sql import func


class TokenNPairs(Base):
    __tablename__ = 'token_pairs'
    token_id_0 = Column(String, ForeignKey('token_names.token_id'))
    token_id_1 = Column(String, ForeignKey('token_names.token_id'))
    exchange_id = Column(String, ForeignKey('exchange_names.exchange_id'))
    pool_id = Column(String)
    last_updated = Column(DateTime(timezone=True), default=func.now())
    ratio = Column(Float)
