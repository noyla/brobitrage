"""Backtest: is Uniswap V2 <-> Sushiswap V2 flash-loan arbitrage profitable?

Replays every reserve change of every pair that exists on both exchanges, computes
the exact best trade size after both 0.3% fees, and subtracts real gas cost.

    python fetch.py    --start 2026-12-14 --end 2026-12-27 --data-dir ./backtest_data
    python backtest.py --data-dir ./backtest_data

What is reported, from most to least optimistic:
  every gap      Gaps after any transaction. Needs private order flow to backrun; most
                 are closed inside the block and are never visible to a normal bot.
  visible        Gaps still open when a block ends. A bot that sees block N and lands
                 FIRST in block N+1 gets these, if it outbids everyone for free.
  uncontested    Visible gaps nobody else closed during block N+1 either.
  "stuck" gaps are listed apart: open for --stuck-blocks or more, which in practice means
  a token that cannot be traded normally (transfer tax, honeypot, paused).
"""
import argparse
import csv
import glob
import json
import os
from bisect import bisect_right
from collections import defaultdict
from math import sqrt

import duckdb
from Crypto.Hash import keccak

FEE = 0.997
WETH = "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2"
USDC = "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48"
# Loan tokens, best first: the profit is counted in the first one a pair contains.
BASES = {
    WETH: ("WETH", 18),
    USDC: ("USDC", 6),
    "0xdac17f958d2ee523a2206206994597c13d831ec7": ("USDT", 6),
    "0x6b175474e89094c44da98b954eedeac495271d0f": ("DAI", 18),
    "0x2260fac5e5542a773aa44fbcfedf7c193bc2c599": ("WBTC", 8),
}
FACTORIES = {
    "uni": ("5c69bee701ef814a2b6a3edd4b1652cb9cc5aa6f",
            "96e8ac4277198ff8b6f785478aa9a39f403cb768dd02cbee326c3e7da348845f"),
    "sushi": ("c0aee478e3658e2610c5f7a4a2e1777ce9e4f2ac",
              "e18a34eb0e04b04f7a0ac29a6e80748dca96319b42c54d679cb821dca90c6303"),
}


def pair_address(exchange, a, b):
    """CREATE2 address of a V2 pair, so no RPC node is needed to look it up."""
    factory, init = FACTORIES[exchange]
    t0, t1 = sorted((a, b))
    salt = keccak.new(digest_bits=256, data=bytes.fromhex(t0[2:] + t1[2:])).hexdigest()
    return "0x" + keccak.new(digest_bits=256, data=bytes.fromhex("ff" + factory + salt + init)).hexdigest()[24:]


def best_trade(a, b):
    """Best size and profit for base -> token in pool a, token -> base in pool b.
    Pools are (base reserve, token reserve). Closed form of max(out(x) - x)."""
    n = FEE * FEE * a[1] * b[0]
    d0 = a[0] * b[1]
    if n <= d0 or not d0:
        return 0.0, 0.0
    d1 = FEE * b[1] + FEE * FEE * a[1]
    return (sqrt(n) * sqrt(d0) - d0) / d1, (sqrt(n) - sqrt(d0)) ** 2 / d1


def best_direction(uni, sushi):
    x1, p1 = best_trade(uni, sushi)
    x2, p2 = best_trade(sushi, uni)
    return ("uni>sushi", x1, p1) if p1 >= p2 else ("sushi>uni", x2, p2)


def words(data):
    return [int(data[2 + i:66 + i], 16) for i in range(0, len(data) - 2, 64)]


def load_pairs(con, data_dir):
    """Pairs for which both pools had at least one event, so both reserves are known."""
    active = {r[0] for r in con.execute(f"select distinct pool from '{data_dir}/events_*.parquet'").fetchall()}
    tokens = [r[0] for r in con.execute(f"select distinct token from '{data_dir}/tokens_*.parquet'").fetchall()]
    pairs, seen, one_sided = [], set(), 0
    for base in BASES:
        for token in tokens:
            if token == base:
                continue
            sushi = pair_address("sushi", base, token)
            if sushi in seen or sushi not in active:
                continue
            seen.add(sushi)
            uni = pair_address("uni", base, token)
            if uni in active:
                pairs.append({"base": base, "token": token, "uni": uni, "sushi": sushi})
            else:
                one_sided += 1
    return pairs, one_sided, len(tokens)


def load_events(con, data_dir, pairs):
    con.execute("create temp table wanted(pool varchar)")
    con.executemany("insert into wanted values (?)", [(p[s],) for p in pairs for s in ("uni", "sushi")])
    rows = con.execute(f"""select pool, block, tx, log, hash, is_sync, data
                           from '{data_dir}/events_*.parquet' semi join wanted using (pool)
                           order by block, tx, log""").fetchall()
    by_pool = defaultdict(list)
    for pool, block, tx, log, h, is_sync, data in rows:
        by_pool[pool].append((block, tx, log, h, is_sync, words(data)))
    return by_pool


def timeline(pair, by_pool):
    """[(block, tx, uni reserves, sushi reserves)] after each transaction touching the pair,
    plus the arbitrages other people actually executed between the two pools.

    A sandwich attack across both pools looks like a huge arbitrage: transaction 1 pushes both
    prices (at a loss), the victim trades, transaction 3 unwinds at a gain. The gap was made by
    the attacker, so in such blocks only the closing state is kept and the unwind is not an arb."""
    base_is_0 = pair["base"] < pair["token"]
    orient = (lambda r: (r[0], r[1])) if base_is_0 else (lambda r: (r[1], r[0]))
    state, merged = {}, []
    for side in ("uni", "sushi"):
        events = by_pool[pair[side]]
        # Reserves before the first event: undo that first swap (Sync is followed by its Swap).
        if len(events) > 1 and events[0][4] and not events[1][4] and events[0][3] == events[1][3]:
            r, s = events[0][5], events[1][5]
            state[side] = orient((r[0] - s[0] + s[2], r[1] - s[1] + s[3]))
        merged += [(e[0], e[1], e[2], side, e) for e in events]
    merged.sort(key=lambda m: m[:3])
    points, arbs, i = [], [], 0
    pushed = {}  # block -> True once a transaction moved both pools at a loss
    sandwiches = set()
    if len(state) == 2:
        points.append((merged[0][0] - 1, 0, state["uni"], state["sushi"]))
    while i < len(merged):
        block, tx = merged[i][:2]
        flow = {"uni": [0, 0], "sushi": [0, 0]}  # what each pool received: base, token
        h = merged[i][4][3]
        while i < len(merged) and merged[i][:2] == (block, tx):
            side, e = merged[i][3], merged[i][4]
            if e[4]:
                state[side] = orient(e[5])
            else:
                s = e[5]
                net = orient((s[0] - s[2], s[1] - s[3]))
                flow[side][0] += net[0]
                flow[side][1] += net[1]
            i += 1
        if len(state) == 2:
            points.append((block, tx, state["uni"], state["sushi"]))
        u, s = flow["uni"], flow["sushi"]
        gain = -(u[0] + s[0])
        if u[0] * s[0] < 0 and u[1] * s[1] < 0 and gain > 0:
            if pushed.get(block):
                sandwiches.add(block)
            else:
                arbs.append((block, tx, h, gain))
        elif u[1] and s[1] and gain < 0:
            pushed[block] = True
    if sandwiches:
        closing = {p[0]: p for p in points}
        points = [p for p in points if p[0] not in sandwiches or p is closing[p[0]]]
        arbs = [a for a in arbs if a[0] not in sandwiches]
    return points, arbs


def find_gaps(points, to_eth, gas_cost, last_block):
    """Collapse consecutive profitable points into one opportunity, taken when it first appears.
    `points` are (block, uni, sushi); `gas_cost(block)` is what executing on that state costs."""
    gaps, current = [], None
    for block, uni, sushi in points:
        direction, size, profit = best_direction(uni, sushi)
        gross, gas = profit * to_eth, gas_cost(block)
        if gross > gas:
            if current is None:
                current = {"block": block, "direction": direction, "size_eth": size * to_eth,
                           "gross_eth": gross, "gas_eth": gas, "net_eth": gross - gas}
        elif current:
            current["blocks_open"] = block - current["block"]
            gaps.append(current)
            current = None
    if current:
        current["blocks_open"] = last_block - current["block"] + 1
        gaps.append(current)
    return gaps


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--data-dir", default="backtest_data")
    p.add_argument("--gas", type=int, default=494_497, help="gas per arbitrage (default: measured in test/Security.js)")
    p.add_argument("--stuck-blocks", type=int, default=300, help="gaps open this long are untradeable (300 = 1 hour)")
    p.add_argument("--out", help="write <out>.json and <out>.csv")
    a = p.parse_args()

    con = duckdb.connect()
    blocks = con.execute(f"select block, base_fee from '{a.data_dir}/blocks_*.parquet' order by block").fetchall()
    base_fee = dict(blocks)
    first, last = blocks[0][0], blocks[-1][0]
    if len(base_fee) != last - first + 1:
        raise SystemExit(f"blocks missing between {first} and {last}: fetch a contiguous range of days")
    days = len(glob.glob(f"{a.data_dir}/blocks_*.parquet"))

    pairs, one_sided, n_tokens = load_pairs(con, a.data_dir)
    by_pool = load_events(con, a.data_dir, pairs)

    # ETH price of each loan token over time, from its own Uniswap V2 WETH pool.
    rates = {WETH: ([0], [1e-18])}
    for base in BASES:
        if base == WETH:
            continue
        pool = pair_address("uni", base, WETH)
        syncs = con.execute(f"select block, data from '{a.data_dir}/events_*.parquet' where pool = ? and is_sync "
                            "order by block, tx, log", [pool]).fetchall()
        xs, ys = [], []
        for block, data in syncs:
            r0, r1 = words(data)
            weth, other = (r0, r1) if WETH < base else (r1, r0)
            xs.append(block)
            ys.append(weth / other * 1e-18)
        if xs:
            rates[base] = (xs, ys)

    def rate(base, block):
        xs, ys = rates[base]
        return ys[max(0, bisect_right(xs, block) - 1)]

    levels = {"every_gap": [], "visible": []}
    arbs_done = []
    for pair in pairs:
        if pair["base"] not in rates:
            continue
        points, arbs = timeline(pair, by_pool)
        name = {"base": BASES[pair["base"]][0], "token": pair["token"]}
        to_eth = rate(pair["base"], points[0][0]) if points else 0
        arbs_done += [{**name, "block": b, "tx": t, "hash": h, "gross_eth": g * rate(pair["base"], b)}
                      for b, t, h, g in arbs]
        # Executing right behind a transaction pays that block's base fee...
        every = find_gaps([(b, u, s) for b, _, u, s in points], to_eth,
                          lambda b: a.gas * base_fee.get(b, base_fee[first]) * 1e-18, last)
        # ...while reacting to a finished block pays the next one's.
        closing = {}
        for b, _, u, s in points:
            closing[b] = (b, u, s)
        visible = find_gaps(list(closing.values()), to_eth,
                            lambda b: a.gas * base_fee.get(b + 1, base_fee[last]) * 1e-18, last)
        levels["every_gap"] += [{**name, **g} for g in every]
        levels["visible"] += [{**name, **g} for g in visible]

    stuck = [g for g in levels["visible"] if g["blocks_open"] >= a.stuck_blocks]
    every = [g for g in levels["every_gap"] if g["blocks_open"] < a.stuck_blocks]
    visible = [g for g in levels["visible"] if g["blocks_open"] < a.stuck_blocks]
    uncontested = [g for g in visible if g["blocks_open"] > 1]

    def stats(rows, key="net_eth"):
        values = sorted((r[key] for r in rows), reverse=True)
        return {"count": len(values), "per_day": round(len(values) / days, 1), "total_eth": round(sum(values), 5),
                "eth_per_day": round(sum(values) / days, 5), "median_eth": values[len(values) // 2] if values else 0,
                "largest_eth": values[0] if values else 0}

    fees = sorted(f for _, f in blocks)
    result = {
        "days": days, "blocks": [first, last], "tokens_seen": n_tokens,
        "pairs_on_both": len(pairs), "pairs_uni_side_silent": one_sided,
        "gas_units": a.gas, "median_base_fee_gwei": fees[len(fees) // 2] / 1e9,
        "eth_usd": 1e-6 / rate(USDC, last),
        "every_gap": stats(every), "visible": stats(visible), "uncontested": stats(uncontested),
        "stuck": stats(stuck), "arbs_done_by_others_gross": stats(arbs_done, "gross_eth"),
    }
    print(json.dumps(result, indent=2))
    if a.out:
        with open(a.out + ".json", "w") as f:
            json.dump(result, f, indent=2)
        rows = [{"kind": k, **r} for k, rs in (("visible", visible), ("stuck", stuck), ("done_by_others", arbs_done))
                for r in rs]
        columns = ["kind", "base", "token", "block", "blocks_open", "direction", "size_eth", "gross_eth", "gas_eth",
                   "net_eth", "tx", "hash"]
        with open(a.out + ".csv", "w", newline="") as f:
            w = csv.DictWriter(f, columns)
            w.writeheader()
            w.writerows(sorted(rows, key=lambda r: (r["kind"], -r.get("net_eth", r["gross_eth"]))))


if __name__ == "__main__":
    main()
