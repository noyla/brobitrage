from sqlalchemy import Column, Integer, String, Float, DateTime, func

from data_miner.src.db.database_wrapper import Base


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