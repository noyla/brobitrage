from sqlalchemy import Column, String

from data_miner.src.db.database_wrapper import Base


class TokenNames(Base):
    __tablename__ = 'token_names'
    token_id = Column(String, primary_key=True)
    token_name = Column(String)
    token_symbol = Column(String)