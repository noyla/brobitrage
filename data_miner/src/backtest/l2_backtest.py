"""Is on-chain arbitrage on Base / Arbitrum profitable? Two independent answers.

    python l2_backtest.py --chain base --data-dir ./l2_data --out base

REAL BOTS   Finds every circular trade that was executed: two or more swaps after which nobody
            except the pools is down any token. Its value is what the pools lost. For every bot
            contract, ALL fees it paid are then subtracted, including failed and empty attempts.
            Part of the gain is often paid away as a bid for order flow, in native ETH that logs do
            not show. So two figures are given: `gain` (upper bound) and `kept`, what stayed with
            the bot's contract or sender in tokens (lower bound: it misses profit sent elsewhere
            or left in native ETH). l2_bids.py measures the bids themselves from trace data.
SIMULATION  Rebuilds V2, V3 and V4 pool prices from events and looks for gaps at the end of every
            block, in two-pool and three-pool (via WETH) routes. A bot sees the block, and lands
            --delays blocks later against whatever prices exist then, or pays for a failed attempt.
"""
import argparse
import glob
import json
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor

import duckdb
import numpy as np

ZERO = "0x" + "0" * 40
# Tokens a gain is counted in. First is WETH, the rest are priced from their WETH or USDC pools.
MAJORS = {
    "base": {"0x4200000000000000000000000000000000000006": "WETH", "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913": "USDC",
             "0xfde4c96c8593536e31f229ea8f37b2ada2699bb2": "USDT", "0xd9aaec86b65d86f6a7b5b1b0c42ffa531710b6ca": "USDbC",
             "0xcbb7c0000ab88b473b1f5afd9ef808440eed33bf": "cbBTC", "0x940181a94a35a4569e4529a3cdfb74e38fd98631": "AERO"},
    "arbitrum": {"0x82af49447d8a07e3bd95bd0d56f35241523fbab1": "WETH", "0xaf88d065e77c8cc2239327c5edb3a432268e5831": "USDC",
                 "0xfd086bc7cd5c481dcc9c85ebe478a1c0b69fcbb9": "USDT", "0xff970a61a04b1ca14834a43f5de4533ebddb5cc8": "USDC.e",
                 "0x2f2a2543b76a4166549f7aab2e75bef0aefc5b0f": "WBTC", "0x912ce59144191c1204e64559fe8253a0e49e6548": "ARB"},
}
Q96 = 2.0 ** 96


# ---------------------------------------------------------------- pool states

def word(i, signed=False, bits=128, col="data"):
    """SQL for the i-th 32-byte word of hex data, as a double. Signed words are summed exactly first."""
    chunks = bits // 32
    terms = []
    for c in range(chunks):
        part = f"('0x' || substr({col}, {64 * i + 64 - 8 * (c + 1) + 1}, 8))::bigint"
        if signed and c == chunks - 1:
            part = f"(case when {part} >= 2147483648 then {part} - 4294967296 else {part} end)"
        terms.append(f"{part}::hugeint * {2 ** (32 * c)}::hugeint" if signed else f"{part}::double * {2.0 ** (32 * c)!r}")
    return f"({' + '.join(terms)})::double"


def load_events(con, src):
    """One row per state-changing event, sorted by pool and time."""
    pool = "case when kind[:2] = 'v4' then t2 else address end"
    v3, v4 = "kind = 'v3_swap'", "kind = 'v4_swap'"
    tick = lambda t: f"(case when {t}[3] = 'f' then ('0x' || right({t}, 8))::bigint - 4294967296 else ('0x' || right({t}, 8))::bigint end)::double"
    con.execute(f"""create table swaps as
        select {pool} pool, block, tx, log, 'cl' kind, true is_swap,
               case when {v4} then -{word(0, True)} else {word(0, True)} end a0,
               case when {v4} then -{word(1, True)} else {word(1, True)} end a1,
               {word(2, bits=160)} / {Q96!r} p, {word(3)} liq, {word(4, True, 32)} tick,
               case when {v4} then {word(5, bits=32)} / 1e6 end fee, 0.0 lo, 0.0 hi
          from {src} where {v3} or {v4}
        union all
        select {pool}, block, tx, log, 'cl', false, 0, 0, 0, case when kind = 'v3_burn' then -{word(0)} else {word(1)} end,
               0, null, {tick("t3")}, {tick('t4')}
          from {src} where kind in ('v3_mint', 'v3_burn') and t4 is not null
        union all
        select {pool}, block, tx, log, 'cl', false, 0, 0, 0, {word(2, True)}, 0, null, {word(0, True, 32)}, {word(1, True, 32)}
          from {src} where kind = 'v4_liquidity'
        union all
        select y.address, y.block, y.tx, y.log, 'v2', s.log is not null,
               coalesce({word(0, col='s.data')} - {word(2, col='s.data')}, 0),
               coalesce({word(1, col='s.data')} - {word(3, col='s.data')}, 0),
               {word(0, col='y.data')}, {word(1, col='y.data')}, 0, null, 0, 0
          from (from {src} where kind = 'v2_sync') y left join (from {src} where kind = 'v2_swap') s
            on y.address = s.address and y.block = s.block and s.log = y.log + 1""")
    return con.execute("from swaps order by pool, block, log").fetchnumpy()


def pool_tokens(con, files, weth, created=None):
    """{pool: (token0, token1, token0 is native ETH)}, by matching swap amounts with token transfers.
    `created` holds currency0 of V4 pools whose creation we saw, which settles the native question.
    token0 is None when it moves in amounts that never match: a token with a transfer tax."""
    created = created or {}
    v2 = "kind = 'v2_swap'"
    side = lambda i: f"""(case when {v2} then (case when into_pool then {word(i)} else {word(i + 2)} end)
                               when kind = 'v4_swap' then (case when into_pool then -1 else 1 end) * {word(i, True)}
                               else (case when into_pool then 1 else -1 end) * {word(i, True)} end)"""
    votes = lambda i: f"sum(n) filter (amount > 0 and abs(amount - {side(i)}) <= 1e-12 * amount)"
    rows = con.execute(f"""select pool, kind, token, {votes(0)} m0, {votes(1)} m1
                           from {files} group by all""").fetchall()
    # How often each token moves, and how often it moves alone, counted per swap.
    seen = con.execute(f"""select pool, unnest(toks) token, count(*), count(*) filter (len(toks) = 1) from
        (select pool, data, list(distinct token) toks from {files} where kind = 'v4_swap' group by all) group by 1, 2""").fetchall()
    moved, alone = defaultdict(dict), defaultdict(dict)
    for pool, token, n, n_alone in seen:
        moved[pool][token], alone[pool][token] = n, n_alone
    tally, kinds = defaultdict(lambda: (defaultdict(int), defaultdict(int))), {}
    for pool, kind, token, m0, m1 in rows:
        if not m0 and not m1:
            continue
        tally[pool][0][token] += m0 or 0
        tally[pool][1][token] += m1 or 0
        kinds[pool] = kind
    out = {}
    for pool, (v0, v1) in tally.items():
        t0, n0 = max(v0.items(), key=lambda kv: kv[1], default=(None, 0))
        t1, n1 = max(v1.items(), key=lambda kv: kv[1], default=(None, 0))
        # V4 pools can hold native ETH, which moves without a Transfer event. In such a pool many swaps
        # move token1 alone; in any other pool token0 shows up too, even if a transfer tax changes its
        # amount. In 9,547 pools with known tokens the share was 0.80-1.00 with ETH and 0-0.05 without.
        if kinds[pool] == "v4_swap" and n1 >= 3 and n0 <= 0.05 * n1:
            swaps = moved[pool][t1]
            if created[pool] == ZERO if pool in created else alone[pool][t1] >= 0.4 * swaps:
                out[pool] = (weth, t1, True)
            elif moved[pool].get(weth, 0) >= 0.95 * swaps and weth < t1:
                out[pool] = (weth, t1, False)  # WETH in every swap, split over several transfers
            else:
                out[pool] = (None, t1, False)
        elif n0 and n1 and t0 < t1:
            out[pool] = (t0, t1, False)
    return out


class Pool:
    """End-of-block states as constant-product pools: V3/V4 use virtual reserves L/p and L*p."""
    __slots__ = ("id", "t0", "t1", "fee", "blocks", "r0", "r1", "cap0", "cap1", "n")


def build_pool(ev, a, b, min_swaps=20):
    s = slice(a, b)
    swap, n = ev["is_swap"][s], int(ev["is_swap"][s].sum())
    if n < min_swaps:
        return None
    block, a0, a1 = ev["block"][s], ev["a0"][s], ev["a1"][s]
    with np.errstate(all="ignore"):
        if ev["kind"][a] == "v2":
            r0, r1 = ev["p"][s], ev["liq"][s]
            b0, b1 = r0 - a0, r1 - a1  # reserves before the swap
            eff = np.where(a0 > 0, -a1 * b0 / (b1 + a1) / a0, -a0 * b1 / (b0 + a0) / a1)
            ok = swap & (np.minimum(np.abs(a0), np.abs(a1)) > 1e5) & (a0 * a1 < 0)
            cap0 = cap1 = np.full(b - a, np.inf)
            fee_events = np.where(ok, 1 - eff, np.nan)
        else:
            last = np.maximum.accumulate(np.where(swap, np.arange(b - a), -1))
            valid = last >= 0
            p, tick = ev["p"][s][last], ev["tick"][s][last]
            # Liquidity added or removed since the last swap counts if it covers the current tick.
            delta = np.where(~swap & (ev["lo"][s] <= tick) & (tick < ev["hi"][s]), ev["liq"][s], 0.0)
            run = np.cumsum(delta)
            liq = np.maximum(ev["liq"][s][last] + run - run[last], 0)
            edges = np.concatenate([ev["lo"][s][~swap], ev["hi"][s][~swap]]).astype(np.int64)
            spacing = int(np.gcd.reduce(edges)) if len(edges) else 0
            r0, r1 = liq / p, liq * p
            # Input that keeps the price inside the current tick range, where liquidity is certain.
            width = max(spacing, 1) if spacing else 10
            low = 1.0001 ** (np.floor(tick / width) * width / 2)
            high = 1.0001 ** ((np.floor(tick / width) + 1) * width / 2)
            cap0 = np.maximum(liq * (1 / low - 1 / p), 0)
            cap1 = np.maximum(liq * (high - p), 0)
            prev_p, prev_l = np.r_[np.nan, p[:-1]], np.r_[np.nan, liq[:-1]]
            net = np.where(a0 > 0, liq * (1 / p - 1 / prev_p) / a0, liq * (p - prev_p) / a1)
            ok = swap & valid & (np.abs(liq / prev_l - 1) < 1e-9) & (np.minimum(np.abs(a0), np.abs(a1)) > 1e5)
            fee_events = np.where(ok, 1 - net, np.nan)
            known = ev["fee"][s]
            known = np.ma.filled(known.astype(float), np.nan) if np.ma.isMaskedArray(known) else known.astype(float)
            if np.isfinite(known).any():
                fee_events = known
            r0, r1 = np.where(valid, r0, np.nan), np.where(valid, r1, np.nan)
    good = np.isfinite(fee_events)
    if good.sum() < 5:
        return None
    mid = np.median(fee_events[good])
    if not -1e-6 <= mid < 0.2:
        return None
    steady = np.mean(np.abs(fee_events[good] - mid) < max(1e-5, 0.02 * mid))
    if steady >= 0.8:
        fee = np.full(b - a, max(mid, 0.0))
    elif ev["kind"][a] == "v2":
        return None  # not a constant-product curve (stable pool)
    else:  # dynamic fee: carry the last observed value forward
        idx = np.maximum.accumulate(np.where(good, np.arange(b - a), -1))
        fee = np.where(idx >= 0, fee_events[idx], mid).clip(0, 0.2)
    end = np.r_[block[1:] != block[:-1], True] & np.isfinite(r0) & (r0 > 0) & (r1 > 0)
    if not end.any():
        return None
    pool = Pool()
    pool.n, pool.blocks, pool.fee = n, block[end], fee[end]
    pool.r0, pool.r1, pool.cap0, pool.cap1 = r0[end], r1[end], cap0[end], cap1[end]
    return pool


def load_pools(ev, tokens):
    names = np.asarray(ev["pool"])
    starts = np.r_[0, np.flatnonzero(names[1:] != names[:-1]) + 1, len(names)]
    pools, dropped = [], 0
    for a, b in zip(starts[:-1], starts[1:]):
        if names[a] not in tokens or tokens[names[a]][0] is None:
            continue
        pool = build_pool(ev, a, b)
        if pool is None:
            dropped += 1
            continue
        pool.id, (pool.t0, pool.t1, _) = names[a], tokens[names[a]]
        pools.append(pool)
    return pools, dropped


# ---------------------------------------------------------------- route math

def leg(pool, token_in, grid):
    """(reserve in, reserve out, fee, max certain input) at each block of `grid`; nan before first seen."""
    i = np.searchsorted(pool.blocks, grid, side="right") - 1
    seen = i >= 0
    fwd = pool.t0 == token_in
    pick = lambda x: np.where(seen, x[i], np.nan)
    return (pick(pool.r0 if fwd else pool.r1), pick(pool.r1 if fwd else pool.r0), pick(pool.fee),
            pick(pool.cap0 if fwd else pool.cap1) / (1 - pick(pool.fee)))


def route_profit(legs, capped):
    """Best profit of a circular route, in units of its first token. out(x) = N x / (D0 + D1 x)."""
    n, d0, d1 = 1.0, 1.0, 0.0
    limit = np.inf
    with np.errstate(all="ignore"):
        for r_in, r_out, fee, cap in legs:
            if capped:  # largest first input that keeps this leg's input under its cap
                back = np.where(n > d1 * cap, d0 * cap / (n - d1 * cap), np.inf)
                limit = np.minimum(limit, np.where(np.isfinite(cap), back, np.inf))
            g = 1 - fee
            n, d0, d1 = g * r_out / r_in * n, d0, d1 + g * n / r_in
        best = np.where(n > d0, (np.sqrt(n * d0) - d0) / d1, 0.0)
        x = np.minimum(best, limit) if capped else best
        return np.nan_to_num(np.where(x > 0, n * x / (d0 + d1 * x) - x, 0.0))


# ---------------------------------------------------------------- analyses

def eth_prices(pools, majors):
    """ETH per smallest unit of each major token (one value for the period), from its busiest pool."""
    names = list(majors)
    price = {names[0]: 1e-18}
    for quote in names[:2]:
        for token in names:
            if token in price or quote not in price:
                continue
            options = [p for p in pools if {p.t0, p.t1} == {token, quote}]
            if options:
                p = max(options, key=lambda p: p.n)
                ratio = p.r1 / p.r0 if p.t0 == token else p.r0 / p.r1
                price[token] = float(np.median(ratio)) * price[quote]
    return price


def real_bots(con, swaps, flows, txs, price, tokens, weth):
    """Native ETH paid into or out of V4 pools has no Transfer event, and bots wrap and unwrap to
    get it. So WETH and ETH are one asset here, measured on the pools' side, where wrapping
    never happens: gain = -(WETH the pools received + native ETH the V4 pools received)."""
    con.execute("create table v4_pool(pool varchar, native boolean)")
    con.executemany("insert into v4_pool values (?, ?)", [(p, t[2]) for p, t in tokens.items() if len(p) == 66] or [("", False)])
    con.execute("create table price(token varchar, eth double)")
    con.executemany("insert into price values (?, ?)", list(price.items()))
    con.execute(f"create table pools_hit as select distinct block, tx, address who from {swaps} where kind in ('v2_swap','v3_swap','v4_swap')")
    con.execute(f"create table liquidity_tx as select distinct block, tx from {swaps} where kind in ('v3_mint','v3_burn','v3_collect','v4_liquidity')")
    con.execute(f"create table txs as from {txs}")
    con.execute(f"""create table native as
        select block, tx, sum(case when native then -{word(0, True)} else 0 end) eth_in, bool_or(native is null) is_unknown
        from {swaps} s left join v4_pool p on s.t2 = p.pool where kind = 'v4_swap' group by all""")
    con.execute(f"""create table arbs as
        with f as (select f.*, p.who is not null is_pool, eth, f.token = '{weth}' is_weth, f.who = '{ZERO}' is_zero,
                          f.who in (x.contract, x.sender) is_bot
                   from {flows} f join txs x using (block, tx) left join pools_hit p using (block, tx, who) left join price using (token)
                   where x.value = 0 and x.status = 1 and x.contract is not null),
             t as (select block, tx,
                       -coalesce(sum(net) filter (is_pool and is_weth), 0) weth_gain,
                       coalesce(sum(gross) filter (is_pool and is_weth), 0) weth_gross,
                       coalesce(sum(net * eth) filter (not is_pool and not is_zero and not is_weth and net > 0), 0) major_gain,
                       coalesce(sum(net * eth) filter (is_bot and not is_pool), 0) kept,
                       bool_or(not is_pool and not is_weth and not is_zero and net > 1e-9 * gross) token_gain,
                       bool_or(not is_pool and not is_weth and not is_zero and net > 1e-9 * gross and eth is null) other_token
                   from f group by block, tx
                   having bool_and(is_pool or is_weth or net >= -1e-9 * gross))
        select block, tx, (weth_gain - coalesce(eth_in, 0)) * 1e-18 + major_gain gain,
               greatest(0, least(kept, (weth_gain - coalesce(eth_in, 0)) * 1e-18 + major_gain)) kept, other_token,
               weth_gain * 1e-18 weth_gain, coalesce(eth_in, 0) * 1e-18 eth_in, major_gain
        from t left join native using (block, tx) anti join liquidity_tx using (block, tx)
        where not coalesce(is_unknown, false)
          and weth_gain - coalesce(eth_in, 0) >= -1e-9 * (weth_gross + abs(coalesce(eth_in, 0)))
          and (token_gain or weth_gain - coalesce(eth_in, 0) > 1e-9 * (weth_gross + abs(coalesce(eth_in, 0))))""")
    con.execute("create table arb as select a.*, t.sender, t.contract, t.fee, t.gas from arbs a join txs t using (block, tx)")
    con.execute("""create table by_contract as
        with s as (select contract, count(*) swap_txs from (select distinct block, tx from pools_hit) join txs using (block, tx) group by 1),
             a as (select contract, count(*) arbs, sum(gain) gain, sum(kept) kept, sum(fee) arb_fees, max(gain) best from arb group by 1),
             f as (select contract, count(*) txs, count(*) filter (status = 0) failed, sum(fee) all_fees from txs semi join a using (contract) group by 1)
        from a join s using (contract) join f using (contract)""")
    sizes = con.execute("""select floor(log10(greatest(gain, 1e-9)))::int size, count(*), sum(gain), sum(kept), sum(fee), median(tx)
                           from arb group by 1 order by 1""").fetchall()
    return {"contracts": con.execute("from by_contract").df().to_dict("records"), "sizes": sizes,
            "unvalued": con.execute("select count(*) from arb where other_token").fetchone()[0]}


def combine_bots(parts, days):
    """Add up each contract over all days, then summarise."""
    total = defaultdict(lambda: defaultdict(float))
    for part in parts:
        for row in part["contracts"]:
            t = total[row["contract"]]
            for k, v in row.items():
                if k == "best":
                    t[k] = max(t[k], v)
                elif k != "contract":
                    t[k] += v
    # A dedicated bot mostly does circular trades, so all its fees are charged to them. Contracts that
    # also do other things are charged only the fees of the circular trades themselves (flattering).
    bots, mixed = [], []
    for contract, t in total.items():
        dedicated = t["arbs"] >= 0.5 * t["swap_txs"]
        fees = t["all_fees"] if dedicated else t["arb_fees"]
        row = {"contract": contract, **{k: int(t[k]) for k in ("arbs", "txs", "failed")}, "best": t["best"], "gain": t["gain"],
               "kept": t["kept"], "fees": fees, "net_upper": t["gain"] - fees, "net_lower": t["kept"] - fees}
        (bots if dedicated else mixed).append(row)
    bots.sort(key=lambda b: -b["net_lower"])

    def summary(rows):
        out = {"contracts": len(rows)}
        for k in ("arbs", "txs", "failed", "gain", "kept", "fees", "net_upper", "net_lower"):
            out[k + "_per_day"] = sum(b[k] for b in rows) / days
        for k in ("net_upper", "net_lower"):
            nets = np.sort([b[k] / days for b in rows])[::-1] if rows else np.zeros(1)
            out[k] = {"positive": int((nets > 0).sum()), "median_per_day": float(np.median(nets)),
                      "over_0.01_eth_per_day": int((nets > 0.01).sum()), "over_0.05_eth_per_day": int((nets > 0.05).sum()),
                      "top3_share": float(nets[:3].clip(0).sum() / max(nets.clip(0).sum(), 1e-18))}
        return out

    sizes = defaultdict(lambda: np.zeros(4))
    for part in parts:
        for size, *values in part["sizes"]:
            sizes[size] += np.array(values[:4], float)
    return {"dedicated_bots": summary(bots), "mixed_use_contracts": summary(mixed),
            "arbs_not_fully_valued": sum(p["unvalued"] for p in parts),
            "by_size": [{"gain_from_eth": 10.0 ** k, "count": int(v[0]), "gain": v[1], "kept": v[2], "fees": v[3]} for k, v in sorted(sizes.items())],
            "top": bots[:15], "bottom": bots[-5:]}


def routes_for(token, pools, hub, weth):
    """All circular routes through `token`: (loan token, [(pool, token in), ...])."""
    for i, a in enumerate(pools):
        for b in pools[i + 1:]:
            qa, qb = (a.t1 if a.t0 == token else a.t0), (b.t1 if b.t0 == token else b.t0)
            if qa == qb:
                yield qa, [(a, qa), (b, token)]
                yield qa, [(b, qa), (a, token)]
            elif weth in (qa, qb):
                direct, other, q = (a, b, qb) if qa == weth else (b, a, qa)
                for h in hub.get(q, ()):
                    yield weth, [(direct, weth), (other, token), (h, q)]
                    yield weth, [(h, weth), (other, q), (direct, token)]


def simulate(pools, price, majors, gas_cost, delays, stuck_blocks, last_block, capped):
    weth = next(iter(majors))
    order = {t: i for i, t in enumerate(majors)}
    by_token, hub = defaultdict(list), defaultdict(list)
    for p in pools:
        if p.t0 in price and p.t1 in price:  # two majors: file under the lesser one
            token, quote = (p.t0, p.t1) if order[p.t0] > order[p.t1] else (p.t1, p.t0)
            by_token[token].append(p)
            if quote == weth:
                hub[token].append(p)
        elif p.t0 in price or p.t1 in price:
            by_token[p.t1 if p.t0 in price else p.t0].append(p)
    hub = {q: sorted(ps, key=lambda p: -p.n)[:2] for q, ps in hub.items()}
    found = []  # token, block, blocks open, net at each delay
    n_routes = 0
    for token, ps in by_token.items():
        routes = list(routes_for(token, ps, {} if token in price else hub, weth))
        if not routes:
            continue
        n_routes += len(routes)
        grid = np.unique(np.concatenate([p.blocks for p in ps]))  # evaluate when a pool of this token moved
        cache = {}
        def get(p, t):
            if (p.id, t) not in cache:
                cache[p.id, t] = leg(p, t, grid)
            return cache[p.id, t]
        best, which = np.zeros(len(grid)), np.full(len(grid), -1)
        for r, (loan, path) in enumerate(routes):
            net = route_profit([get(p, t) for p, t in path], capped) * price[loan] - gas_cost
            better = net > best
            best[better], which[better] = net[better], r
        open_ = best > 0
        starts = np.flatnonzero(open_ & ~np.r_[False, open_[:-1]])
        for s in starts:
            stop = s + int(np.argmin(open_[s:])) if not open_[s:].all() else None
            length = int((grid[stop] if stop is not None else last_block + 1) - grid[s])
            loan, path = routes[which[s]]
            when = np.array([grid[s] + d - 1 for d in delays])
            later = route_profit([leg(p, t, when) for p, t in path], capped) * price[loan] - gas_cost
            found.append((token, int(grid[s]), length, best[s], later))
    # Bots close real gaps within seconds. One that stays open for minutes belongs to a token that cannot be
    # traded normally: transfer taxes, or a collapsed token whose pool has far less liquidity than modelled.
    # Such a token's other gaps are not believable either (major tokens lose only the stuck gap).
    bad = {f[0] for f in found if f[2] >= stuck_blocks} - set(majors)
    kept = [f for f in found if f[0] not in bad and f[2] < stuck_blocks]
    res = {"tokens": len(by_token), "routes": n_routes, "gaps": len(kept), "tokens_dropped_as_untradeable": len(bad),
           "gaps_dropped": len(found) - len(kept), "gaps_dropped_eth": float(sum(f[3] for f in found if f[0] in bad))}
    for i, d in enumerate(delays):
        nets = np.array([f[4][i] for f in kept]) if kept else np.zeros(0)
        won = nets[nets > 0]
        res[f"delay_{d}"] = {"won": len(won), "won_eth": float(won.sum()), "failed": int((nets <= 0).sum()),
                             "net_eth": float(won.sum() - (nets <= 0).sum() * gas_cost * FAIL_SHARE),
                             "largest": float(won.max()) if len(won) else 0.0,
                             "without_10_largest": float(np.sort(won)[:-10].sum()) if len(won) > 10 else 0.0}
    return res, kept


STUCK_SECONDS = 300
FAIL_SHARE = 0.4  # a reverted attempt stops at the first check and burns less gas


def analyse_day(job):
    a, day = job
    src = lambda name: f"read_parquet('{a.data_dir}/{a.chain}_{name}_{day}.parquet')"
    majors = MAJORS[a.chain]
    weth, usdc = list(majors)[:2]
    con = duckdb.connect(config={"threads": 2, "memory_limit": "4GB", "temp_directory": f"{a.data_dir}/spill_{a.chain}_{day}"})
    created = dict(con.execute(f"select t2, '0x' || right(t3, 40) from {src('swaps')} where kind = 'v4_init'").fetchall())
    tokens = pool_tokens(con, src("tokens"), weth, created)
    ev = load_events(con, src("swaps"))
    con.execute("drop table swaps")
    pools, dropped = load_pools(ev, tokens)
    del ev
    price = eth_prices(pools, majors)
    first_block, last_block, gas_price = con.execute(
        f"select min(block), max(block), median(fee / gas) filter (gas > 0 and fee > 0) from {src('txs')}").fetchone()
    # Measured, not assumed: Base went from 2 s to 0.2 s blocks in late 2026.
    block_seconds = 86400 / (last_block - first_block + 1)
    gas_cost = a.gas * gas_price
    out = {"day": day, "eth_usd": 1e-6 / price[usdc], "gas_cost_eth": gas_cost, "block_seconds": block_seconds, "pools_priced": len(pools), "pools_not_priced": dropped,
           "bots": real_bots(con, src("swaps"), src("flows"), src("txs"), price, tokens, weth)}
    con.execute(f"copy arb to '{a.data_dir}/{a.chain}_arbs_{day}.parquet' (format parquet)")
    con.close()
    for label, capped in (("simulation", False), ("simulation_conservative_size", True)):
        out[label], kept = simulate(pools, price, majors, gas_cost, a.delays, int(STUCK_SECONDS / block_seconds), last_block, capped)
        out[label]["largest_gaps"] = [(t, b, n, float(x)) for t, b, n, x, _ in sorted(kept, key=lambda f: -f[3])[:5]]
    return out


def combine(parts, delays):
    days = len(parts)
    mean = lambda k: sum(p[k] for p in parts) / days
    out = {"days": [p["day"] for p in parts], **{k: mean(k) for k in ("eth_usd", "gas_cost_eth", "block_seconds", "pools_priced", "pools_not_priced")},
           "real_bots": combine_bots([p["bots"] for p in parts], days)}
    for label in ("simulation", "simulation_conservative_size"):
        sims = [p[label] for p in parts]
        out[label] = {k + "_per_day": sum(s[k] for s in sims) / days for k in ("routes", "gaps", "gaps_dropped")}
        for d in delays:
            rows = [s[f"delay_{d}"] for s in sims]
            out[label][f"delay_{d}"] = {k: sum(r[k] for r in rows) / days for k in ("won", "won_eth", "failed", "net_eth")}
            out[label][f"delay_{d}"]["net_eth_each_day"] = [r["net_eth"] for r in rows]
        out[label]["largest_gaps"] = sorted((g for s in sims for g in s["largest_gaps"]), key=lambda g: -g[3])[:8]
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--chain", required=True, choices=list(MAJORS))
    p.add_argument("--data-dir", default="l2_data")
    p.add_argument("--days", default="*", help="glob for the date part, e.g. 2026-12-2*")
    p.add_argument("--gas", type=int, default=494_497, help="gas per arbitrage (measured in test/Security.js)")
    p.add_argument("--delays", type=int, nargs="+", help="blocks between seeing a gap and landing")
    p.add_argument("--workers", type=int, default=2, help="days analysed in parallel, up to ~5 GB of memory each")
    p.add_argument("--out", help="write <out>.json")
    a = p.parse_args()
    a.delays = a.delays or [1, 2, 5, 10, 25]
    # `txs` is written last, so its presence means the day is complete.
    days = sorted(f[-18:-8] for f in glob.glob(f"{a.data_dir}/{a.chain}_txs_{a.days}.parquet"))
    if not days:
        raise SystemExit("no data: run l2_fetch.py first")
    with ProcessPoolExecutor(a.workers) as pool:
        parts = list(pool.map(analyse_day, [(a, d) for d in days]))
    text = json.dumps({"chain": a.chain, "amounts_in": "ETH", **combine(parts, a.delays)}, indent=1)
    print(text)
    if a.out:
        with open(a.out + ".json", "w") as f:
            f.write(text)


if __name__ == "__main__":
    main()
