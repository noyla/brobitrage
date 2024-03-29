from sqlalchemy import Column, Integer, String, Float, DateTime, ForeignKey, func
from data_miner.src.db.base import Base


class CrossExchange(Base):
    __tablename__ = 'cross_exchange'
    id = Column(Integer, primary_key=True)
    higher_exchange_id = Column(String, ForeignKey('exchange_names.exchange_id'))
    higher_exchange_ratio = Column(Float)
    lower_exchange_id = Column(String, ForeignKey('exchange_names.exchange_id'))
    lower_exchange_ratio = Column(Float)
    pool_id_higher = Column(String, ForeignKey('token_pairs.pool_id'))
    pool_id_lower = Column(String, ForeignKey('token_pairs.pool_id'))
    discovery_timestamp = Column(DateTime(timezone=True), default=func.utcnow())
    gross_revenue_pct = Column(Float)
    gross_profit_pct = Column(Float)
