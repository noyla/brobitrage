"""Count lending liquidations per day on Base or Arbitrum, without downloading the logs themselves.

    python liq_scan.py --chain arbitrum --start 2025-12-22 --end 2026-12-21

Reads one small column (the event type) and appends one JSON line per day to <data-dir>/<chain>_scan.jsonl:
the number of events of each kind, and the row groups that hold liquidations, for liq_fetch.py to read.
"""
import argparse
import collections
import datetime as dt
import hashlib
import json
import os
from concurrent.futures import ThreadPoolExecutor

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from l2_fetch import HttpFile, list_files, topic

LIQUIDATIONS = {
    # Aave V2/V3 and forks (Spark, Seamless, Radiant, ...)
    topic("LiquidationCall(address,address,address,uint256,uint256,address,bool)"): "aave",
    topic("Liquidate(bytes32,address,address,uint256,uint256,uint256,uint256,uint256)"): "morpho",
    # Compound V2 and forks (Moonwell, ...)
    topic("LiquidateBorrow(address,address,uint256,address,uint256)"): "compound2",
    # Compound V3 takes the position over, then sells the collateral at a discount to anyone
    topic("BuyCollateral(address,address,uint256,uint256)"): "compound3",
    topic("Liquidate(address,address,address,uint256,uint256)"): "euler",
    topic("LogLiquidate(address,uint256,uint256,address)"): "fluid",
}
# The moment Compound V3 takes a position over, and its collateral goes on sale
ABSORB = topic("AbsorbCollateral(address,address,address,uint256,uint256)")
ORACLES = {
    topic("AnswerUpdated(int256,uint256,uint256)"): "chainlink",
    topic("PriceFeedUpdate(bytes32,uint64,int64,uint64)"): "pyth",
    topic("ValueUpdate(uint256,bytes32,uint256)"): "redstone",
}


def scan_file(job):
    wanted = pa.array(list(LIQUIDATIONS))
    file, groups = pq.ParquetFile(HttpFile(*job), pre_buffer=True), []
    for g in range(file.metadata.num_row_groups):
        column = file.read_row_group(g, columns=["TOPIC1"])["TOPIC1"]
        found = pc.value_counts(column.filter(pc.is_in(column, value_set=wanted))).to_pylist()
        if found:
            groups.append([job[0], job[1], g, {LIQUIDATIONS[f["values"]]: f["counts"] for f in found}])
    return groups


def scan_day(chain, day, workers):
    files = list_files(chain, "logs", day)
    with ThreadPoolExecutor(workers) as pool:
        groups = [g for found in pool.map(scan_file, files) for g in found]
    kinds = collections.Counter()
    for g in groups:
        kinds.update(g[3])
    return {"day": day, "files": len(files), "kinds": dict(kinds), "groups": groups}


def load_scan(path):
    return {r["day"]: r for r in map(json.loads, open(path))} if os.path.exists(path) else {}


# Rank days by liquidations: read all of the busiest 5, then 4 of the next 15, 4 of the next 60, 6 of the rest.
STRATA = [(5, 5), (15, 4), (60, 4), (None, 6)]


def sample_days(scans, strata=STRATA):
    """{day: number of days it stands for}. The choice depends only on the scan, never on the results."""
    ranked = sorted(scans.values(), key=lambda r: (-sum(r["kinds"].values()), r["day"]))
    out, start = {}, 0
    for size, take in strata:
        group = ranked[start:start + size] if size else ranked[start:]
        start += len(group)
        chosen = sorted(group, key=lambda r: hashlib.sha256(r["day"].encode()).hexdigest())[:take]
        out.update({r["day"]: len(group) / len(chosen) for r in chosen})
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--chain", required=True, choices=["base", "arbitrum"])
    p.add_argument("--start", required=True, type=dt.date.fromisoformat)
    p.add_argument("--end", required=True, type=dt.date.fromisoformat, help="inclusive")
    p.add_argument("--data-dir", default="l2_data")
    p.add_argument("--workers", type=int, default=16)
    p.add_argument("--parallel-days", type=int, default=2)
    a = p.parse_args()
    os.makedirs(a.data_dir, exist_ok=True)
    path = f"{a.data_dir}/{a.chain}_scan.jsonl"
    done = load_scan(path)
    days = [str(a.start + dt.timedelta(d)) for d in range((a.end - a.start).days + 1)]
    days = [d for d in days if d not in done]
    with ThreadPoolExecutor(a.parallel_days) as pool, open(path, "a") as out:
        for r in pool.map(lambda d: scan_day(a.chain, d, a.workers), days):
            out.write(json.dumps(r) + "\n")
            out.flush()
            print(r["day"], r["files"], "files", r["kinds"], flush=True)


if __name__ == "__main__":
    main()
