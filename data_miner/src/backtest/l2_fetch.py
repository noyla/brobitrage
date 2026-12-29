"""Download DEX activity for Base or Arbitrum from the AWS Public Blockchain dataset (no API key).

    python l2_fetch.py --chain base --start 2026-12-15 --end 2026-12-21 --data-dir ./l2_data

Only the needed Parquet columns are read, via HTTP ranges. Per day it writes:
  swaps    every V2, Solidly, V3, PancakeSwap V3, Algebra and V4 swap/sync/mint/burn event
  flows    net token movement per address, for transactions with two or more swaps
  tokens   which token moved in or out of each pool (pool contracts are never queried)
  txs      sender, contract, fee and status of every transaction, including failed ones
"""
import argparse
import datetime as dt
import io
import os
import re
import shutil
import time
from concurrent.futures import ThreadPoolExecutor

import duckdb
import pyarrow.parquet as pq
import requests
from Crypto.Hash import keccak

BUCKET = "https://aws-public-blockchain.s3.us-east-2.amazonaws.com"


def topic(signature):
    return "0x" + keccak.new(digest_bits=256, data=signature.encode()).hexdigest()


TOPICS = {
    topic("Sync(uint112,uint112)"): "v2_sync",
    topic("Swap(address,uint256,uint256,uint256,uint256,address)"): "v2_swap",
    topic("Sync(uint256,uint256)"): "v2_sync",
    topic("Swap(address,address,uint256,uint256,uint256,uint256)"): "v2_swap",
    topic("Swap(address,address,int256,int256,uint160,uint128,int24)"): "v3_swap",
    topic("Swap(address,address,int256,int256,uint160,uint128,int24,uint128,uint128)"): "v3_swap",
    topic("Swap(address,address,int256,int256,uint160,uint128,int24,uint24,uint24)"): "v3_swap",
    topic("Mint(address,address,int24,int24,uint128,uint256,uint256)"): "v3_mint",
    topic("Burn(address,int24,int24,uint128,uint256,uint256)"): "v3_burn",
    topic("Collect(address,address,int24,int24,uint128,uint128)"): "v3_collect",
    topic("Swap(bytes32,address,int128,int128,uint160,uint128,int24,uint24)"): "v4_swap",
    topic("ModifyLiquidity(bytes32,address,int24,int24,int256,bytes32)"): "v4_liquidity",
    topic("Initialize(bytes32,address,address,uint24,int24,address,uint160,int24)"): "v4_init",
    topic("Transfer(address,address,uint256)"): "transfer",
    topic("Deposit(address,uint256)"): "deposit",
    topic("Withdrawal(address,uint256)"): "withdrawal",
}
LOG_COLUMNS = ["BLOCK_NUMBER", "TRANSACTION_INDEX", "LOG_INDEX", "ADDRESS", "DATA", "TOPIC1", "TOPIC2", "TOPIC3", "TOPIC4"]
TX_COLUMNS = ["BLOCK_NUMBER", "TRANSACTION_INDEX", "FROM_ADDRESS", "TO_ADDRESS", "VALUE", "TRANSACTION_FEE", "GAS_USED", "STATUS"]
SWAPS = "('v2_swap', 'v3_swap', 'v4_swap')"


class HttpFile(io.RawIOBase):
    """Read-only seekable file over HTTP range requests."""

    def __init__(self, url, size):
        self.url, self.size, self.pos, self.session = url, size, 0, requests.Session()

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, offset, whence=0):
        self.pos = {0: 0, 1: self.pos, 2: self.size}[whence] + offset
        return self.pos

    def read(self, n=-1):
        n = self.size - self.pos if n is None or n < 0 else min(n, self.size - self.pos)
        if n <= 0:
            return b""
        for attempt in range(5):
            try:
                r = self.session.get(self.url, headers={"Range": f"bytes={self.pos}-{self.pos + n - 1}"}, timeout=120)
                if r.status_code == 206 and len(r.content) == n:
                    self.pos += n
                    return r.content
            except requests.RequestException:
                pass
            time.sleep(2 ** attempt)
        raise RuntimeError(f"could not read {self.url}")


def list_files(chain, table, day):
    r = requests.get(f"{BUCKET}/?list-type=2&prefix=v1.1/sonarx/{chain}/{table}/date={day}/", timeout=60)
    r.raise_for_status()
    if "<IsTruncated>true" in r.text:
        raise RuntimeError("file list truncated")
    files = re.findall(r"<Key>([^<]+\.parquet)</Key>.*?<Size>(\d+)</Size>", r.text)
    return [(f"{BUCKET}/{key}", int(size)) for key, size in files]


def number(expr):
    """Low 128 bits of a hex word as a double (exact enough: balances are compared with a tolerance)."""
    parts = [f"('0x' || substr({expr}, {len_from}, 8))::bigint::double * {2.0 ** (32 * p)!r}"
             for p, len_from in ((3, 33), (2, 41), (1, 49), (0, 57))]
    return "(" + " + ".join(parts) + ")"


def fetch_logs(job):
    url, size, dest = job
    table = pq.ParquetFile(HttpFile(url, size), pre_buffer=True).read(columns=LOG_COLUMNS)
    con = duckdb.connect(config={"threads": 1})
    con.register("raw", table)
    kinds = ", ".join(f"('{t}', '{k}')" for t, k in TOPICS.items())
    con.execute(f"""copy (
        select BLOCK_NUMBER::bigint block, TRANSACTION_INDEX::int tx, LOG_INDEX::int log, lower(ADDRESS) address,
               kind, substr(DATA, 3) as data, TOPIC2 t2, TOPIC3 t3, TOPIC4 t4
        from raw join (values {kinds}) k(topic, kind) on raw.TOPIC1 = k.topic
        where kind <> 'transfer' or (TOPIC4 is null and length(DATA) = 66)
    ) to '{dest}' (format parquet)""")


def fetch_txs(job):
    url, size, dest = job
    table = pq.ParquetFile(HttpFile(url, size), pre_buffer=True).read(columns=TX_COLUMNS)
    con = duckdb.connect(config={"threads": 1})
    con.register("raw", table)
    con.execute(f"""copy (select BLOCK_NUMBER::bigint block, TRANSACTION_INDEX::int tx, lower(FROM_ADDRESS) sender,
        lower(TO_ADDRESS) contract, VALUE as value, coalesce(TRANSACTION_FEE, 0) fee, GAS_USED::bigint gas,
        STATUS::int status from raw) to '{dest}' (format parquet)""")


def fetch_day(chain, day, data_dir, workers):
    names = ("swaps", "flows", "tokens", "txs")
    out = {n: os.path.join(data_dir, f"{chain}_{n}_{day}.parquet") for n in names}
    if all(os.path.exists(p) for p in out.values()):
        return f"{chain} {day} cached"
    tmp = os.path.join(data_dir, f"tmp_{chain}_{day}")
    os.makedirs(tmp, exist_ok=True)
    logs = [(u, s, f"{tmp}/log_{i}.parquet") for i, (u, s) in enumerate(list_files(chain, "logs", day))]
    txs = [(u, s, f"{tmp}/tx_{i}.parquet") for i, (u, s) in enumerate(
        list_files(chain, "transactions", day) + list_files(chain, "transactions_failed", day))]
    if not logs or not txs:
        raise RuntimeError(f"no {chain} data published for {day}")
    with ThreadPoolExecutor(workers) as pool:
        list(pool.map(fetch_logs, logs))
        list(pool.map(fetch_txs, txs))

    con = duckdb.connect(config={"threads": 3, "memory_limit": "6GB", "temp_directory": tmp})
    # The same row can appear in several files.
    con.execute(f"create table ev as select distinct on (block, log) * from '{tmp}/log_*.parquet'")
    con.execute(f"""create view moves as
        select block, tx, address token, '0x' || substr(t2, 27) src, '0x' || substr(t3, 27) dst,
               {number('data')} amount from ev where kind = 'transfer'
        union all select block, tx, address, null, '0x' || substr(t2, 27), {number('data')} from ev
            where kind = 'deposit' and t2 is not null and length(data) = 64
        union all select block, tx, address, '0x' || substr(t2, 27), null, {number('data')} from ev
            where kind = 'withdrawal' and t2 is not null and length(data) = 64""")
    con.execute(f"create table n_swaps as select block, tx, count(*) n from ev where kind in {SWAPS} group by all")
    queries = {
        "swaps": """select block, tx, log, address, kind, data, t2, t3, t4 from ev
                    where kind not in ('transfer', 'deposit', 'withdrawal') order by block, log""",
        "flows": """select block, tx, token, who, sum(amount) net, sum(abs(amount)) gross from (
                        select block, tx, token, dst who, amount from moves where dst is not null
                        union all select block, tx, token, src, -amount from moves where src is not null)
                    semi join (from n_swaps where n >= 2) using (block, tx) group by all having gross > 0""",
        # For single-swap transactions only: there the transfer amounts identify the pool's tokens beyond doubt.
        "tokens": f"""with s as (select e.block, e.tx, address, case when kind = 'v4_swap' then t2 else address end pool,
                          kind, data from ev e join n_swaps using (block, tx) where n = 1 and kind in {SWAPS}
                          qualify row_number() over (partition by pool order by block) <= 200)
                      select s.pool, any_value(s.kind) kind, m.token, m.dst = s.address into_pool, m.amount, s.data, count(*) n
                      from s join moves m using (block, tx) where s.address in (m.src, m.dst)
                      group by s.pool, m.token, into_pool, m.amount, s.data""",
        "txs": f"select distinct on (block, tx) * from '{tmp}/tx_*.parquet'",
    }
    for name, q in queries.items():
        con.execute(f"copy ({q}) to '{out[name]}.tmp' (format parquet, compression zstd)")
        os.replace(out[name] + ".tmp", out[name])
    n = con.execute("select sum(n) from n_swaps").fetchone()[0]
    con.close()
    shutil.rmtree(tmp)
    return f"{chain} {day} ok, {n} swaps"


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--chain", required=True, choices=["base", "arbitrum"])
    p.add_argument("--start", required=True, type=dt.date.fromisoformat)
    p.add_argument("--end", required=True, type=dt.date.fromisoformat, help="inclusive")
    p.add_argument("--data-dir", default="l2_data")
    p.add_argument("--workers", type=int, default=4)
    a = p.parse_args()
    os.makedirs(a.data_dir, exist_ok=True)
    for d in range((a.end - a.start).days + 1):
        started = time.time()
        print(fetch_day(a.chain, str(a.start + dt.timedelta(d)), a.data_dir, a.workers),
              f"{time.time() - started:.0f}s", flush=True)


if __name__ == "__main__":
    main()
