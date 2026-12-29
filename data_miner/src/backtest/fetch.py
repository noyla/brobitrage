"""Download the on-chain data the backtest needs.

Source: the AWS Public Blockchain dataset (anonymous, no API key). For every day
we fetch the full Ethereum log file (~0.5-1.2 GB), keep only the Uniswap-V2-style
Sync/Swap events plus the list of ERC-20s that moved, and delete the raw file.

    python fetch.py --start 2026-12-14 --end 2026-12-27 --data-dir ./backtest_data
"""
import argparse
import datetime as dt
import os
import re
from concurrent.futures import ThreadPoolExecutor

import duckdb
import requests

BUCKET = "https://aws-public-blockchain.s3.us-east-2.amazonaws.com"
SYNC = "0x1c411e9a96e071241c2f21f7726b17ae89e3cab4c78be50e062b03a9fffbbad1"
SWAP = "0xd78ad95fa46c994b6551d0da85fc275fe613ce37657fb8d5e3d130840159d822"
TRANSFER = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"


def download(table, day, dest):
    listing = requests.get(f"{BUCKET}/?list-type=2&prefix=v1.0/eth/{table}/date={day}/", timeout=60)
    listing.raise_for_status()
    keys = re.findall(r"<Key>([^<]+\.parquet)</Key>", listing.text)
    if not keys:
        raise RuntimeError(f"no {table} data published for {day}")
    paths = []
    for i, key in enumerate(keys):
        path = f"{dest}.{i}"
        with requests.get(f"{BUCKET}/{key}", stream=True, timeout=120) as r:
            r.raise_for_status()
            with open(path, "wb") as f:
                for chunk in r.iter_content(1 << 22):
                    f.write(chunk)
        # A dropped connection must not become a silently short day.
        if os.path.getsize(path) != int(r.headers["Content-Length"]):
            raise RuntimeError(f"truncated download: {key}")
        paths.append(path)
    return paths


def fetch_day(day, data_dir):
    out = {t: os.path.join(data_dir, f"{t}_{day}.parquet") for t in ("events", "tokens", "blocks")}
    if all(os.path.exists(p) for p in out.values()):
        return f"{day} cached"
    raw = []
    try:
        raw += (logs := download("logs", day, os.path.join(data_dir, f"raw_logs_{day}")))
        raw += (blocks := download("blocks", day, os.path.join(data_dir, f"raw_blocks_{day}")))
        con = duckdb.connect(config={"threads": 2})
        queries = {
            "events": f"""select lower(address) pool, block_number block, transaction_index tx, log_index log,
                                 transaction_hash hash, topics[1] = '{SYNC}' is_sync, data
                          from read_parquet({logs}) where topics[1] in ('{SYNC}', '{SWAP}')""",
            # 3 topics + data = ERC-20 (ERC-721 transfers have 4 topics)
            "tokens": f"""select distinct lower(address) token from read_parquet({logs})
                          where topics[1] = '{TRANSFER}' and len(topics) = 3""",
            "blocks": f"""select number block, timestamp ts, base_fee_per_gas base_fee from read_parquet({blocks})""",
        }
        for name, q in queries.items():
            con.execute(f"copy ({q}) to '{out[name]}.tmp' (format parquet, compression zstd)")
            os.replace(out[name] + ".tmp", out[name])
        n = con.execute(f"select count(*) from '{out['events']}'").fetchone()[0]
        return f"{day} ok, {n} events"
    finally:
        for p in raw:
            os.remove(p)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--start", required=True, type=dt.date.fromisoformat)
    p.add_argument("--end", required=True, type=dt.date.fromisoformat, help="inclusive")
    p.add_argument("--data-dir", default="backtest_data")
    p.add_argument("--workers", type=int, default=3, help="parallel days; each needs ~1.2 GB of disk")
    a = p.parse_args()
    os.makedirs(a.data_dir, exist_ok=True)
    days = [str(a.start + dt.timedelta(d)) for d in range((a.end - a.start).days + 1)]
    with ThreadPoolExecutor(a.workers) as pool:
        for msg in pool.map(lambda d: fetch_day(d, a.data_dir), days):
            print(msg, flush=True)


if __name__ == "__main__":
    main()
