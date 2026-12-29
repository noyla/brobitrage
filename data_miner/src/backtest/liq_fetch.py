"""Download everything about the liquidations of chosen days (run liq_scan.py first).

    python liq_fetch.py --chain arbitrum --sample                       # the days liq_backtest.py expects
    python liq_fetch.py --chain arbitrum --days 2026-02-05 2026-12-15   # or your own choice

Per day it writes to --data-dir:
  liq_logs     every log of every transaction that contains a liquidation
  liq_oracle   every price-feed update (Chainlink, Pyth, RedStone)
  liq_eth      every native ETH transfer inside those transactions (event logs do not show these)
  liq_reads    which price feeds each of those transactions read
  liq_absorbs  when Compound V3 took positions over
  liq_blocks   the time of each block
  liq_txs      every transaction, failed ones included, sent to a contract that liquidated something that day
  liq_tries    failed ones among those that name a borrower (or vault) liquidated that day
"""
import argparse
import os
import time
from concurrent.futures import ThreadPoolExecutor

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from l2_bids import KEPT_SENDS
from l2_fetch import HttpFile, list_files
from liq_backtest import decode, loan_name
from liq_scan import ABSORB, LIQUIDATIONS, ORACLES, load_scan, sample_days

KEY = ["BLOCK_NUMBER", "TRANSACTION_INDEX"]
LOG = KEY + ["LOG_INDEX", "ADDRESS", "DATA", "TOPIC1", "TOPIC2", "TOPIC3", "TOPIC4"]
TX = KEY + ["FROM_ADDRESS", "TO_ADDRESS", "VALUE", "TRANSACTION_FEE", "GAS_USED", "STATUS"]
TRACE = KEY + ["FROM_ADDRESS", "TO_ADDRESS", "VALUE", "TYPE", "PATH", "STATUS"]


def tx_key(table):
    block, tx = (pc.cast(table[c], pa.int64()) for c in KEY)
    return pc.add(pc.multiply(block, 1_000_000), tx)


def liquidation_keys(group):
    url, size, g, _ = group
    table = pq.ParquetFile(HttpFile(url, size), pre_buffer=True).read_row_group(g, columns=KEY + ["TOPIC1"])
    table = table.filter(pc.is_in(table["TOPIC1"], value_set=pa.array(list(LIQUIDATIONS))))
    return tx_key(table).to_numpy()


def read_logs(job, keys):
    """(all logs of the wanted transactions, all oracle updates) of one file, reading wide columns only where needed."""
    file, logs, oracle = pq.ParquetFile(HttpFile(*job), pre_buffer=True), [], []
    for g in range(file.metadata.num_row_groups):
        light = file.read_row_group(g, columns=KEY + ["LOG_INDEX", "TOPIC1"])
        of_liq = pc.is_in(tx_key(light), value_set=keys)
        of_oracle = pc.is_in(light["TOPIC1"], value_set=pa.array(list(ORACLES)))
        n_liq, n_oracle = pc.sum(of_liq).as_py() or 0, pc.sum(of_oracle).as_py() or 0
        if n_liq:
            full = file.read_row_group(g, columns=LOG)
            logs.append(full.filter(of_liq))
            oracle.append(full.filter(of_oracle))
        elif n_oracle:
            oracle.append(file.read_row_group(g, columns=LOG).filter(of_oracle))
    return logs, oracle


def read_absorbs(job):
    file, out = pq.ParquetFile(HttpFile(*job), pre_buffer=True), []
    for g in range(file.metadata.num_row_groups):
        mask = pc.equal(file.read_row_group(g, columns=["TOPIC1"])["TOPIC1"], ABSORB)
        if pc.sum(mask).as_py():
            out.append(file.read_row_group(g, columns=KEY + ["ADDRESS", "TOPIC4"]).filter(mask))
    return out or [file.schema_arrow.empty_table().select(KEY + ["ADDRESS", "TOPIC4"])]


def read_txs(job, contracts):
    file, out = pq.ParquetFile(HttpFile(*job), pre_buffer=True), []
    for g in range(file.metadata.num_row_groups):
        mask = pc.is_in(pc.utf8_lower(pc.cast(file.read_row_group(g, columns=["TO_ADDRESS"])["TO_ADDRESS"], pa.string())), value_set=contracts)
        if pc.sum(mask).as_py():
            out.append(file.read_row_group(g, columns=TX).filter(mask))
    return out


def read_senders(job, keys):
    file = pq.ParquetFile(HttpFile(*job), pre_buffer=True)
    table = file.read(columns=KEY + ["TO_ADDRESS"])
    return table.filter(pc.is_in(tx_key(table), value_set=keys))["TO_ADDRESS"].to_pylist()


def read_traces(job, keys, feeds):
    """Calls that moved ETH, failed, or went to a price feed, inside the wanted transactions."""
    file, out = pq.ParquetFile(HttpFile(*job), pre_buffer=True), []
    for g in range(file.metadata.num_row_groups):
        mask = pc.is_in(tx_key(file.read_row_group(g, columns=KEY)), value_set=keys)
        if pc.sum(mask).as_py():
            table = file.read_row_group(g, columns=TRACE).filter(mask)
            to_feed = pc.is_in(pc.utf8_lower(pc.cast(table["TO_ADDRESS"], pa.string())), value_set=feeds)
            moved_eth = pc.fill_null(pc.greater(table["VALUE"], 0), False)  # empty for read-only and delegate calls
            out.append(table.filter(pc.or_(to_feed, pc.or_(moved_eth, pc.invert(table["STATUS"])))))
    return out


def named(data, names):
    """Which of these addresses occur in some call data. Bots pack it tightly, so any byte can be the start."""
    data = (data or "").lower().removeprefix("0x")[:6000]
    return {data[i:i + 40] for i in range(0, len(data) - 39, 2)} & names


def read_tries(job, contracts, names):
    file, out = pq.ParquetFile(HttpFile(*job), pre_buffer=True), []
    for g in range(file.metadata.num_row_groups):
        table = file.read_row_group(g, columns=KEY + ["TO_ADDRESS", "INPUT"])
        table = table.filter(pc.is_in(pc.utf8_lower(pc.cast(table["TO_ADDRESS"], pa.string())), value_set=contracts))
        for block, tx, data in zip(*(table[c].to_pylist() for c in KEY + ["INPUT"])):
            out += [(int(block), int(tx), "0x" + n) for n in named(data, names)]
    return out


def fetch_tries(chain, day, data_dir, workers):
    path = lambda n: f"{data_dir}/{chain}_liq_{n}_{day}.parquet"
    if os.path.exists(path("tries")):
        return
    con = duckdb.connect()
    logs = con.execute(f"select address, data, t1, t2, t3, t4 from '{path('logs')}' where t1 in ({', '.join(map(repr, LIQUIDATIONS))})")
    columns = [c[0] for c in logs.description]
    names = {loan_name(decode(dict(zip(columns, row)), [], ""))[2:] for row in logs.fetchall()}
    contracts = pa.array([c for c, in con.execute(f"select distinct contract from '{path('txs')}'").fetchall()])
    with ThreadPoolExecutor(workers) as pool:
        tries = [t for found in pool.map(lambda j: read_tries(j, contracts, names), list_files(chain, "transactions_failed", day)) for t in found]
    block, tx, name = zip(*tries) if tries else ((), (), ())
    table = pa.table({"block": pa.array(block, pa.int64()), "tx": pa.array(tx, pa.int32()), "name": pa.array(name, pa.string())})
    save([table], path("tries"), "select * from raw order by all")


def save(tables, path, query):
    con = duckdb.connect(config={"threads": 2})
    con.register("raw", pa.concat_tables(tables, promote_options="permissive"))
    con.execute(f"copy ({query}) to '{path}.tmp' (format parquet, compression zstd)")
    os.replace(path + ".tmp", path)


def fetch_day(chain, scan, data_dir, workers):
    day, start = scan["day"], time.time()
    out = {n: f"{data_dir}/{chain}_liq_{n}_{day}.parquet" for n in ("logs", "oracle", "eth", "reads", "blocks", "txs")}
    absorbs = f"{data_dir}/{chain}_liq_absorbs_{day}.parquet"
    if scan["groups"] and not os.path.exists(absorbs):
        with ThreadPoolExecutor(workers) as pool:
            tables = [t for found in pool.map(read_absorbs, list_files(chain, "logs", day)) for t in found]
        save(tables, absorbs, """select BLOCK_NUMBER::bigint block, TRANSACTION_INDEX::int tx, lower(ADDRESS) protocol,
            '0x' || lower(right(TOPIC4, 40)) coll from raw order by all""")
    if all(map(os.path.exists, out.values())):
        return f"{chain} {day} cached"
    if not scan["groups"]:
        return f"{chain} {day} has no liquidations"
    with ThreadPoolExecutor(workers) as pool:
        keys = pa.array(np.unique(np.concatenate(list(pool.map(liquidation_keys, scan["groups"])))))
        found = list(pool.map(lambda j: read_logs(j, keys), list_files(chain, "logs", day)))
        tx_files = list_files(chain, "transactions", day)
        contracts = {c.lower() for found_ in pool.map(lambda j: read_senders(j, keys), tx_files) for c in found_ if c}
        contracts = pa.array(sorted(contracts))
        failed = list_files(chain, "transactions_failed", day)
        txs = [t for found_ in pool.map(lambda j: read_txs(j, contracts), tx_files + failed) for t in found_]
        feeds = pa.array(sorted({x.lower() for _, oracle in found for t in oracle for x in pc.unique(t["ADDRESS"]).to_pylist()}))
        calls = [t for found_ in pool.map(lambda j: read_traces(j, keys, feeds), list_files(chain, "traces", day)) for t in found_]
        blocks = list(pool.map(lambda j: pq.read_table(HttpFile(*j), columns=["BLOCK_NUMBER", "TIMESTAMP"]), list_files(chain, "blocks", day)))
    save(blocks, out["blocks"], "select BLOCK_NUMBER::bigint block, TIMESTAMP::bigint ts from raw order by 1")
    save(calls, out["reads"], f"""select distinct BLOCK_NUMBER::bigint block, TRANSACTION_INDEX::int tx, lower(TO_ADDRESS) feed from raw
        where lower(TO_ADDRESS) in ({', '.join(f"'{f}'" for f in feeds.to_pylist()) or "''"})""")
    save(calls, out["eth"], f"""with calls as (select BLOCK_NUMBER::bigint block, TRANSACTION_INDEX::int tx, lower(FROM_ADDRESS) src,
        lower(TO_ADDRESS) dst, VALUE::double * 1e-18 eth, TYPE type, coalesce(PATH, '') path, STATUS::boolean ok from raw) {KEPT_SENDS}""")
    log_query = """select BLOCK_NUMBER::bigint block, TRANSACTION_INDEX::int tx, LOG_INDEX::int log, lower(ADDRESS) address,
        substr(DATA, 3) as data, TOPIC1 t1, TOPIC2 t2, TOPIC3 t3, TOPIC4 t4 from raw order by all"""
    save([t for logs, _ in found for t in logs], out["logs"], log_query)
    save([t for _, oracle in found for t in oracle], out["oracle"], log_query)
    save(txs, out["txs"], """select distinct on (block, tx) BLOCK_NUMBER::bigint block, TRANSACTION_INDEX::int tx,
        lower(FROM_ADDRESS) sender, lower(TO_ADDRESS) contract, VALUE::double as value, coalesce(TRANSACTION_FEE, 0)::double fee,
        GAS_USED::bigint gas, STATUS::int status from raw""")
    return f"{chain} {day} ok, {len(keys)} liquidation transactions, {time.time() - start:.0f}s"


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--chain", required=True, choices=["base", "arbitrum"])
    p.add_argument("--days", nargs="+", default=[])
    p.add_argument("--sample", action="store_true", help="a stratified sample of the scanned days")
    p.add_argument("--data-dir", default="l2_data")
    p.add_argument("--workers", type=int, default=6)
    a = p.parse_args()
    scans = load_scan(f"{a.data_dir}/{a.chain}_scan.jsonl")
    for day in a.days + (sorted(sample_days(scans)) if a.sample else []):
        print(fetch_day(a.chain, scans[day], a.data_dir, a.workers), flush=True)
        if scans[day]["groups"]:
            fetch_tries(a.chain, day, a.data_dir, a.workers)


if __name__ == "__main__":
    main()
