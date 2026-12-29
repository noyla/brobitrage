"""How much of their profit do arbitrage bots pay away? Reads one day of transaction traces.

    python l2_backtest.py --chain base --days 2026-12-15     # writes the list of arbitrages
    python l2_bids.py     --chain base --day 2026-12-15

Event logs do not show native ETH payments; traces do. For every arbitrage found by l2_backtest.py
this adds up the ETH its contract and sender sent to anyone except pools and the WETH contract.
A recipient paid by --shared or more different bots is a shared service (an order-flow auction or
the block producer), so that is a cost. Other recipients are assumed to be the bot's own wallets.
"""
import argparse
import os
from concurrent.futures import ThreadPoolExecutor

import duckdb
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from l2_backtest import MAJORS
from l2_fetch import HttpFile, list_files

COLUMNS = ["BLOCK_NUMBER", "TRANSACTION_INDEX", "FROM_ADDRESS", "TO_ADDRESS", "VALUE", "TYPE", "PATH", "STATUS"]


# A call can succeed inside a call that is later reverted (bots try a swap, look at the result and undo
# it). The traces still list its ETH, though nothing moved. PATH is the position in the call tree, "4,1,3".
KEPT_SENDS = """select block, tx, src, dst, eth from calls c
    where ok and type = 'call' and eth > 0 and not exists (from calls r where not r.ok and r.block = c.block and r.tx = c.tx
        and (r.path = '' or starts_with(c.path || ',', r.path || ',')))"""


def fetch_sends(con, a, dest):
    """Every native ETH transfer that took effect inside an arbitrage transaction."""
    keys = pa.array(con.execute("select distinct block * 100000 + tx k from arb").fetchnumpy()["k"])

    def read(job):
        table = pq.ParquetFile(HttpFile(*job), pre_buffer=True).read(columns=COLUMNS)
        block, tx = (pc.cast(table[c], pa.int64()) for c in ("BLOCK_NUMBER", "TRANSACTION_INDEX"))
        wanted = pc.is_in(pc.add(pc.multiply(block, 100000), tx), value_set=keys)
        return table.filter(pc.and_(wanted, pc.or_(pc.fill_null(pc.greater(table["VALUE"], 0), False), pc.invert(table["STATUS"]))))

    with ThreadPoolExecutor(a.workers) as pool:
        traces = pa.concat_tables(pool.map(read, list_files(a.chain, "traces", a.day)))
    con.register("raw", traces)
    con.execute("""create table calls as select BLOCK_NUMBER::bigint block, TRANSACTION_INDEX::int tx, lower(FROM_ADDRESS) src,
        lower(TO_ADDRESS) dst, VALUE::double * 1e-18 eth, TYPE type, coalesce(PATH, '') path, STATUS::boolean ok from raw""")
    # Also one empty row per arbitrage, so that a later run can tell which transactions were read.
    con.execute(f"copy ({KEPT_SENDS} union all select distinct block, tx, null, null, 0 from arb) to '{dest}' (format parquet)")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--chain", required=True, choices=list(MAJORS))
    p.add_argument("--day", required=True)
    p.add_argument("--data-dir", default="l2_data")
    p.add_argument("--shared", type=int, default=3)
    p.add_argument("--workers", type=int, default=6)
    a = p.parse_args()
    con = duckdb.connect(config={"threads": 2, "memory_limit": "3GB"})
    base = f"{a.data_dir}/{a.chain}"
    con.execute(f"create table arb as from '{base}_arbs_{a.day}.parquet'")
    cache = f"{base}_sends_{a.day}.parquet"
    if not os.path.exists(cache) or con.execute(f"select count(*) from arb anti join '{cache}' using (block, tx)").fetchone()[0]:
        fetch_sends(con, a, cache)
    con.execute(f"create table sends as from '{cache}' where src is not null")
    weth = next(iter(MAJORS[a.chain]))
    con.execute(f"""create table paid as select s.block, s.tx, a.contract, s.dst, sum(s.eth) eth
        from sends s join arb a using (block, tx)
        where s.src in (a.contract, a.sender) and s.dst not in (a.contract, a.sender, '{weth}')
          and s.dst not in (select distinct address from '{base}_swaps_{a.day}.parquet')
        group by all""")
    con.execute(f"create table shared as select dst, count(distinct contract) bots, count(*) n, sum(eth) eth from paid group by dst having bots >= {a.shared}")
    print("shared recipients (address, bots paying, payments, ETH):")
    for row in con.execute("from shared order by eth desc limit 10").fetchall():
        print("  ", *row)
    # Replace the ETH amounts taken from V4 swap logs by what really moved: pool hooks can take a cut.
    con.execute(f"""create table manager as select distinct address from '{base}_swaps_{a.day}.parquet' where kind = 'v4_swap'""")
    con.execute("""create table real_eth as select block, tx, sum(case when dst in (from manager) then eth else 0 end)
                   - sum(case when src in (from manager) then eth else 0 end) eth_in from sends group by all""")
    con.execute("""create table result as
        with g as (select arb.* exclude (gain, eth_in), arb.gain logged_gain, weth_gain + major_gain - coalesce(r.eth_in, 0) gain
                   from arb left join real_eth r using (block, tx)),
             b as (select block, tx, sum(eth) eth from paid semi join shared using (dst) group by all)
        select g.*, least(coalesce(b.eth, 0), greatest(gain, 0)) bid from g left join b using (block, tx)""")
    print("gain from logs, gain from traces:", *con.execute("select sum(logged_gain), sum(gain) from result").fetchone())
    n, gain, bid, fee = con.execute("select count(*), sum(gain), sum(bid), sum(fee) from result").fetchone()
    print(f"arbitrages {n}, gain {gain:.3f} ETH, bids {bid:.3f}, their transaction fees {fee:.3f}, left {gain - bid - fee:.3f}")
    print("with a bid: count, median share paid:", *con.execute("select count(*), median(bid / gain) from result where bid > 0").fetchone())
    con.execute(f"""create table bots as
        with r as (select contract, count(*) arbs, sum(gain) gain, sum(bid) bid from result group by 1),
             s as (select contract, count(*) swaps from (select distinct block, tx from '{base}_swaps_{a.day}.parquet' where kind like '%_swap')
                   join '{base}_txs_{a.day}.parquet' using (block, tx) group by 1),
             f as (select contract, sum(fee) fees from '{base}_txs_{a.day}.parquet' semi join r using (contract) group by 1)
        select *, gain - bid - fees net from r join s using (contract) join f using (contract) where arbs >= 0.5 * swaps""")
    print("dedicated bots: count, gain, bids, all fees, net:", *con.execute("select count(*), sum(gain), sum(bid), sum(fees), sum(net) from bots").fetchone())
    print("  positive, median net, over 0.01 ETH, over 0.05 ETH, top 3 net:", *con.execute(
        """select count(*) filter (net > 0), median(net), count(*) filter (net > 0.01), count(*) filter (net > 0.05),
           (select sum(net) from (select net from bots order by net desc limit 3)) from bots""").fetchone())
    for row in con.execute("select contract, arbs, round(gain, 4), round(bid, 4), round(fees, 4), round(net, 4) from bots order by net desc limit 10").fetchall():
        print("  ", *row)


if __name__ == "__main__":
    main()
