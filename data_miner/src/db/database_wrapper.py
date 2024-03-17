import psycopg2


class PostgresClient:
    def __init__(self, dbname, user, password, host):
        self.conn = psycopg2.connect(
            dbname=dbname,
            user=user,
            password=password,
            host=host
        )
        self.create_tables()

    def create_tables(self):
        commands = (
            """
            CREATE TABLE IF NOT EXISTS cross_exchange (
                higher_exchange_id VARCHAR(255),
                higher_exchange_ratio DOUBLE PRECISION,
                lower_exchange_id VARCHAR(255),
                lower_exchange_ratio DOUBLE PRECISION,
                token_id VARCHAR(255),
                discovery_timestamp BIGINT,
                gross_revenue_pct DOUBLE PRECISION,
                gross_profit_pct DOUBLE PRECISION
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS exchange_names (
                exchange_id VARCHAR(255) PRIMARY KEY,
                exchange_name VARCHAR(255),
                exchange_symbol VARCHAR(255)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS token_names (
                token_id VARCHAR(255) PRIMARY KEY,
                token_name VARCHAR(255),
                token_symbol VARCHAR(255)
            )
            """
        )
        cur = self.conn.cursor()
        for command in commands:
            cur.execute(command)
        self.conn.commit()
        cur.close()

    def add_cross_exchange_entry(self, higher_exchange_id, higher_exchange_ratio,
                                 lower_exchange_id, lower_exchange_ratio,
                                 token_id, discovery_timestamp):
        # Example calculations. Adjust as needed.
        gross_revenue_pct = (higher_exchange_ratio - lower_exchange_ratio) / lower_exchange_ratio * 100
        gross_profit_pct = gross_revenue_pct * 0.9  # Adjust this formula as per your requirement

        cur = self.conn.cursor()
        cur.execute("""
            INSERT INTO cross_exchange (higher_exchange_id, higher_exchange_ratio,
                                        lower_exchange_id, lower_exchange_ratio,
                                        token_id, discovery_timestamp, gross_revenue_pct, gross_profit_pct)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """, (higher_exchange_id, higher_exchange_ratio, lower_exchange_id,
                  lower_exchange_ratio, token_id, discovery_timestamp, gross_revenue_pct, gross_profit_pct))
        self.conn.commit()
        cur.close()

    def add_exchange_name(self, exchange_id, exchange_name, exchange_symbol):
        cur = self.conn.cursor()
        cur.execute("""
            INSERT INTO exchange_names (exchange_id, exchange_name, exchange_symbol)
            VALUES (%s, %s, %s)
            """, (exchange_id, exchange_name, exchange_symbol))
        self.conn.commit()
        cur.close()

    def add_token_name(self, token_id, token_name, token_symbol):
        cur = self.conn.cursor()
        cur.execute("""
            INSERT INTO token_names (token_id, token_name, token_symbol)
            VALUES (%s, %s, %s)
            """, (token_id, token_name, token_symbol))
        self.conn.commit()
        cur.close()

    def get_cross_exchange_data(self):
        cur = self.conn.cursor()
        query = """
        SELECT ce.higher_exchange_id, en1.exchange_name AS higher_exchange_name, en1.exchange_symbol AS higher_exchange_symbol,
               ce.higher_exchange_ratio,
               ce.lower_exchange_id, en2.exchange_name AS lower_exchange_name, en2.exchange_symbol AS lower_exchange_symbol,
               ce.lower_exchange_ratio,
               ce.token_id, tn.token_name, tn.token_symbol,
               ce.discovery_timestamp, ce.gross_revenue_pct, ce.gross_profit_pct
        FROM cross_exchange ce
        LEFT JOIN exchange_names en1 ON ce.higher_exchange_id = en1.exchange_id
        LEFT JOIN exchange_names en2 ON ce.lower_exchange_id = en2.exchange_id
        LEFT JOIN token_names tn ON ce.token_id = tn.token_id
        """
        cur.execute(query)
        rows = cur.fetchall()
        cur.close()
        return rows
