"""Would a flash-loan liquidation bot make money on Base or Arbitrum?

    python liq_scan.py     --chain arbitrum --start 2025-12-22 --end 2026-12-21
    python liq_fetch.py    --chain arbitrum --sample
    python liq_backtest.py --chain arbitrum --out liq_arbitrum

For every liquidation on the sampled days this works out
  gross    collateral received minus debt repaid, at the market price of that minute (the "bonus")
  value    what the transaction really left for its maker after swaps and flash-loan fees: everything
           that reached an address which is not a pool, a lending protocol or the borrower; at most
           gross, since anything above that comes from other trades in the same transaction
  wait     how long the loan had certainly been liquidatable: the time since the price feed it uses
           reached a level at least as bad as when it was liquidated (Compound V3: since the protocol
           took the position over and put its collateral on sale). Time during which the trade was
           allowed but not yet worth half its final value does not count: waiting was right then.
           Nor does time before the last failed attempt on the same loan: a liquidator who tries and
           fails shows that it could not be had yet, whatever the price feed said.
  auction  Chainlink sells the right to use a new price first (SVR). The winner liquidates in the same
           transaction and passes most of the bonus on as its bid; speed does not win these. For
           everybody else that price counts from the sale on, or if nobody buys it, from 31 s after
           it was published.
A bot that needs D seconds to react could only have taken the liquidations with wait > D. It earns
their value minus gas; on the others that were worth trying it pays for a failed attempt.
Day totals are weighted by the number of days each sampled day stands for.
"""
import argparse
import collections
import io
import json
import os
import zipfile
from bisect import bisect_left
from concurrent.futures import ProcessPoolExecutor

import duckdb
import numpy as np
import requests

from l2_backtest import MAJORS
from l2_fetch import topic
from liq_scan import LIQUIDATIONS, ORACLES, load_scan, sample_days

NULL = "0x" + "0" * 40
TRANSFER, DEPOSIT, WITHDRAWAL = (topic(s) for s in ("Transfer(address,address,uint256)", "Deposit(address,uint256)", "Withdrawal(address,uint256)"))
KLINES = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision/data/spot/daily/klines"
DECIMALS = {"WETH": 18, "WBTC": 8, "cbBTC": 8, "USDC": 6, "USDT": 6, "USDC.e": 6, "USDbC": 6}
AUCTION = topic("SecondaryRoundIdUpdated(uint32)")
AUCTION_USERS = {"aave", "morpho", "compound3", "euler"}  # protocols whose markets read auctioned prices
UNSOLD_SECONDS = 31  # measured: an auctioned price nobody buys can be used by everybody after 30 to 31 s
MAX_DEBT = 50e6  # more than this in one transaction is a made-up token, not a loan
FAIL_SHARE = 0.4  # as in l2_backtest.py: a failed attempt stops early


def words(data):
    return [int(data[i:i + 64], 16) for i in range(0, len(data) - 63, 64)]


def addr(word):
    return "0x" + (f"{word:064x}" if isinstance(word, int) else word)[-40:]


def binance(symbol, day, data_dir):
    """Price at each second of a UTC day."""
    path = f"{data_dir}/{symbol}_1s_{day}.npy"
    if not os.path.exists(path):
        r = requests.get(f"{KLINES}/{symbol}/1s/{symbol}-1s-{day}.zip", timeout=60)
        r.raise_for_status()
        z = zipfile.ZipFile(io.BytesIO(r.content))
        rows = [l.split(",") for l in z.read(z.namelist()[0]).decode().splitlines() if l[0].isdigit()]
        stamp = np.array([int(r[0]) for r in rows])
        second = stamp // (10 ** 6 if stamp[0] > 10 ** 14 else 10 ** 3) % 86400
        series = np.full(86400, np.nan)
        series[second] = [float(r[4]) for r in rows]
        known = np.flatnonzero(~np.isnan(series))  # fill missing seconds with the last known price
        np.save(path, series[known[np.maximum(np.searchsorted(known, np.arange(86400), side="right") - 1, 0)]])
    return np.load(path)


def token_moves(logs, eth, weth):
    """[(token, from, to, amount)] of one transaction. Native ETH counts as WETH."""
    moves = [(l["address"], addr(l["t2"]), addr(l["t3"]), int(l["data"][:64], 16)) for l in logs
             if l["t1"] == TRANSFER and l["t4"] is None and len(l["data"]) >= 64]
    minted = collections.Counter((a, b, x) for t, a, b, x in moves if t == weth and NULL in (a, b))
    for l in logs:  # some WETH contracts log Deposit/Withdrawal, some a Transfer from/to zero, some both
        if l["address"] == weth and l["t1"] in (DEPOSIT, WITHDRAWAL) and len(l["data"]) == 64:
            who, x = addr(l["t2"]), int(l["data"], 16)
            m = (NULL, who, x) if l["t1"] == DEPOSIT else (who, NULL, x)
            if minted[m] > 0:
                minted[m] -= 1
            else:
                moves.append((weth, *m))
    return moves + [(weth, a, b, x * 1e18) for a, b, x in eth]


def decode(log, moves, weth):
    """One liquidation event as {kind, borrower, coll, coll_amount, debt, debt_amount}. Tokens the event
    does not name are found by their amount among the transfers; None if that fails."""
    kind, w, at = LIQUIDATIONS[log["t1"]], words(log["data"]), log["address"]

    def token(amount, source=None, dest=None):
        for t, a, b, x in moves:
            if abs(x - amount) <= 1e-9 * amount and source in (None, a) and dest in (None, b) and NULL not in (a, b):
                return t
        return None

    def redeemed(vault):
        """What came out of a receipt-token contract (cToken or Euler vault)."""
        got = [(t, x) for t, a, b, x in moves if a == vault and t != vault and x > 0]
        return max(got, key=lambda g: g[1]) if len({t for t, _ in got}) == 1 else (None, 0)

    if kind == "aave":
        out = addr(log["t4"]), addr(log["t2"]), w[1], addr(log["t3"]), w[0]
    elif kind == "morpho":
        out = addr(log["t4"]), token(w[2], source=at), w[2], token(w[0], dest=at), w[0]
    elif kind == "compound3":
        out = None, addr(log["t3"]), w[1], token(w[0], dest=at), w[0]
    elif kind == "compound2":
        if len(w) == 2:  # some forks index the three addresses
            w = [int(log["t2"], 16), int(log["t3"], 16), w[0], int(log["t4"], 16), w[1]]
        coll, amount = redeemed(addr(w[3]))
        out = addr(w[1]), coll, amount, token(w[2], dest=at), w[2]
    elif kind == "euler":
        coll, amount = redeemed(addr(w[0]))
        out = addr(log["t3"]), coll, amount, token(w[1]), w[1]
    else:  # fluid
        out = None, token(w[1]), w[1], token(w[2]), w[2]
    return dict(zip(("borrower", "coll", "coll_amount", "debt", "debt_amount"), out), kind=kind, protocol=at)


def loan_name(liq):
    """What a bot has to name to go for this loan: its borrower, or the vault where a protocol sells in bulk."""
    return liq["borrower"] or liq["protocol"]


def net_flows(moves):
    net = collections.defaultdict(lambda: collections.defaultdict(float))
    for t, a, b, x in moves:
        net[a][t] -= x
        net[b][t] += x
    return net


class Prices:
    """USD per raw token unit over a day: Binance for ETH and BTC, 1 for dollars, and for every other
    token the nearest swap seen in the liquidation transactions themselves."""

    def __init__(self, chain, series, second_of):
        self.majors, self.series, self.second_of, self.swaps = MAJORS[chain], series, second_of, {}

    def major(self, token, block):
        name = self.majors.get(token)
        if name not in DECIMALS:
            return None
        series = self.series.get({"WETH": "ETH", "WBTC": "BTC", "cbBTC": "BTC"}.get(name))
        usd = 1.0 if series is None else series[self.second_of(block)]
        return usd / 10 ** DECIMALS[name]

    def get(self, token, block):
        p = self.major(token, block)
        if p is None and token in self.swaps:
            blocks, values = self.swaps[token]
            i = bisect_left(blocks, block)
            i = min((j for j in (i - 1, i) if 0 <= j < len(blocks)), key=lambda j: abs(blocks[j] - block))
            p = values[i]
        return p

    def index(self, token, block):
        """The series this token follows: ETH (also staked ETH), BTC, "" for a dollar, None if none of them."""
        p = self.get(token, block) if token else None
        if not p:
            return None
        s = self.second_of(block)
        for name, low, high in (("ETH", 0.93, 1.4), ("BTC", 0.95, 1.05)):
            if any(low < p * 10 ** d / self.series[name][s] < high for d in (18, 8)):
                return name
        return "" if any(0.9 < p * 10 ** d < 1.3 for d in (18, 6)) else None

    def learn(self, trades):
        """trades: (block, token in, amount in, token out, amount out) of single pools."""
        for _ in range(2):  # the second round prices tokens that only trade against a token priced in the first
            found = collections.defaultdict(list)
            for block, t0, x0, t1, x1 in trades:
                for t, x, q, y in ((t0, x0, t1, x1), (t1, x1, t0, x0)):
                    p = self.get(q, block)
                    if p and self.major(t, block) is None and t not in self.swaps:
                        found[t].append((block, p * y / x))
            for t, rows in found.items():
                rows.sort()
                middle = np.median([v for _, v in rows])
                rows = [r for r in rows if 0.5 < r[1] / middle < 2]
                self.swaps[t] = [b for b, _ in rows], [v for _, v in rows]


def pool_trades(block, net, skip):
    for who, flows in net.items():
        if who in skip:
            continue
        flows = [(t, x) for t, x in flows.items() if abs(x) > 1000]
        if len(flows) == 2 and flows[0][1] * flows[1][1] < 0:
            (a, x), (b, y) = flows
            yield block, a, abs(x), b, abs(y)


class Feed:
    """The updates of one price feed. `wait` is measured in blocks."""

    def __init__(self, rows):
        rows.sort()
        self.keys, self.values = [r[:2] for r in rows], [r[2] for r in rows]
        self.level = float(np.median(self.values))

    def wait(self, block, tx, bad_if_up):
        """Blocks since the feed reached a level at least as bad as at (block, tx) without leaving it."""
        i = bisect_left(self.keys, (block, tx)) - 1
        if i < 0:
            return None
        now, sign = self.values[i], -1 if bad_if_up else 1
        while i > 0 and sign * self.values[i - 1] <= sign * now:
            i -= 1
        return block - self.keys[i][0] if i > 0 else None  # None: since before the first update of the day


def load_feeds(rows):
    feeds = collections.defaultdict(list)
    for r in rows:
        kind = ORACLES[r["t1"]]
        if kind == "chainlink":
            key, value = "", int(r["t2"], 16) if r["t2"] else words(r["data"])[0]  # some contracts index nothing
        elif kind == "redstone":
            value, key = words(r["data"])[:2]
        else:
            key, value = r["t2"], words(r["data"])[1]
        if 0 < value < 2 ** 200:
            feeds[r["address"], key].append((r["block"], r["tx"], value))
    return {k: Feed(v) for k, v in feeds.items()}


def matches(feed, price):
    """Does the feed quote this token in dollars? Tried for the usual decimals of tokens and feeds."""
    if not price:
        return False
    return any(abs(feed.level / 10 ** f / (price * 10 ** d) - 1) < 0.1 for f in (8, 18) for d in (6, 8, 18))


def public_after(ages, default):
    """Seconds until a protocol lets everybody use an auctioned price. They all wait for that moment, so most
    ordinary liquidations come right then. ages: whole seconds from the newest price to each of them."""
    ages = [a for a in ages if a <= 12]
    return collections.Counter(ages).most_common(1)[0][0] if len(ages) >= 20 else default


def public_feed(feed, sales, after_unsold):
    """The feed as everybody else sees it: each price counts from the first sale after it was published, or
    without one from after_unsold(block), even if newer prices are out by then. sales: sorted (block, tx)."""
    rows = []
    for key, value in zip(reversed(feed.keys), reversed(feed.values)):
        j = bisect_left(sales, key)
        usable = min([(after_unsold(key[0]), -1)] + sales[j:j + 1])
        if not rows or usable < rows[-1][:2]:  # else a newer price became usable first
            rows.append((*usable, value))
    return Feed(rows[::-1])


def since_public(wait, newest, released):
    """Blocks since an auctioned price was public. wait: blocks since the price was that bad; newest:
    blocks since the last update; released: blocks since the last update had to be public by now."""
    # If it came sooner after the newest price, the price had only just become usable: no opening.
    return max(wait - released, 0) if newest >= released else 0


def since_failure(tries, block, tx):
    """Blocks since the last failed attempt before (block, tx), None without one. Later ones just lost the race."""
    i = bisect_left(tries, (block, tx)) - 1
    return block - tries[i][0] if i >= 0 else None


def find_wait(liq, reads, feeds, price_of, block, tx, auctioned=(), released=0):
    """Blocks. A loan is as unhealthy as at its liquidation only once every feed is that bad."""
    is_dollar = lambda feed: any(abs(feed.level / 10 ** f - 1) < 0.02 for f in (8, 18))
    waits = []
    for (address, key), feed in feeds.items():
        if address not in reads or is_dollar(feed):
            continue
        of_debt, of_coll = matches(feed, price_of(liq["debt"])), matches(feed, price_of(liq["coll"]))
        if key != "" and not (of_debt or of_coll):  # one contract holding many feeds: which one was read is unknown
            continue
        w = feed.wait(block, tx, bad_if_up=of_debt and not of_coll)
        if w is not None and address in auctioned:
            w = since_public(w, block - feed.keys[bisect_left(feed.keys, (block, tx)) - 1][0], released)
        if w is not None:
            waits.append(w)
    return min(waits) if waits else None


def worthwhile_seconds(value, legs, series, second, limit):
    """How long before `second` the trade was already worth half its final value, without a break.
    legs: (index name, USD amount), positive for collateral and negative for debt."""
    start = max(0, second - int(np.ceil(limit)))
    worth = np.full(second - start + 1, value, float)
    for name, usd in legs:
        if name:
            path = series[name][start:second + 1]
            worth += usd * (path / path[-1] - 1)
    poor = np.flatnonzero(worth < value / 2)
    return limit if len(poor) == 0 else float(second - start - poor[-1] - 1)


def analyse_day(job):
    chain, day, data_dir = job
    con = duckdb.connect(config={"threads": 1})
    src = lambda n: f"read_parquet('{data_dir}/{chain}_liq_{n}_{day}.parquet')"
    def rows(q):
        cur = con.execute(q)
        names = [d[0] for d in cur.description]
        return [dict(zip(names, r)) for r in cur.fetchall()]
    weth = next(iter(MAJORS[chain]))
    block_ts = con.execute(f"select block, ts from {src('blocks')} order by 1").fetchnumpy()
    n_blocks, midnight = len(block_ts["block"]), int(block_ts["ts"][0]) // 86400 * 86400
    second_of = lambda b: min(int(block_ts["ts"][min(np.searchsorted(block_ts["block"], b), n_blocks - 1)] - midnight), 86399)
    prices = Prices(chain, {s: binance(s + "USDT", day, data_dir) for s in ("ETH", "BTC")}, second_of)
    feeds = load_feeds(rows(f"select * from {src('oracle')}"))
    logs, eth, reads = (collections.defaultdict(list) for _ in range(3))
    for l in rows(f"select * from {src('logs')} order by block, tx, log"):
        logs[l["block"], l["tx"]].append(l)
    for r in rows(f"select * from {src('eth')}"):
        eth[r["block"], r["tx"]].append((r["src"], r["dst"], r["eth"]))
    for r in rows(f"select * from {src('reads')}"):
        reads[r["block"], r["tx"]].append(r["feed"])
    meta = {(r["block"], r["tx"]): r for r in rows(f"select * from {src('txs')} semi join (select distinct block, tx from {src('logs')}) using (block, tx)")}

    absorbs = collections.defaultdict(list)
    for r in rows(f"select * from {src('absorbs')} order by block, tx"):
        absorbs[r["protocol"], r["coll"]].append((r["block"], r["tx"]))

    tries = collections.defaultdict(list)
    for r in rows(f"select * from {src('tries')} order by block, tx"):
        tries[r["name"]].append((r["block"], r["tx"]))

    def absorbed(liq, block, tx):
        """Compound V3 sells collateral from the moment it takes a position over: blocks since the last time."""
        times = absorbs[liq["protocol"], liq["coll"]]
        i = bisect_left(times, (block, tx + 1)) - 1
        return block - times[i][0] if i >= 0 else None

    # Prices sold by auction: every feed seen in one on this or an earlier day
    history = con.execute(f"""select distinct address from read_parquet('{data_dir}/{chain}_liq_logs_*.parquet', filename=true)
        where t1 = '{AUCTION}' and right(filename, 18) <= '{day}.parquet'""").fetchall()
    auctioned = {a for a, in history}
    ages = collections.defaultdict(list)
    for k, ls in logs.items():
        used = [f for f in feeds if f[0] in auctioned and f[0] in reads[k]]
        if len(used) == 1 and not any(l["t1"] == AUCTION for l in ls):
            i = bisect_left(feeds[used[0]].keys, k) - 1
            if i >= 0:
                for kind in {LIQUIDATIONS[l["t1"]] for l in ls if l["t1"] in LIQUIDATIONS}:
                    ages[kind].append(second_of(k[0]) - second_of(feeds[used[0]].keys[i][0]))
    # Protocols with their own rule (Moonwell waits 10 s) or none: measured from when they liquidate
    lags = {kind: public_after(ages[kind], 0) for kind in set(LIQUIDATIONS.values()) - AUCTION_USERS}
    sales = collections.defaultdict(list)
    for k, ls in sorted(logs.items()):
        for a in {l["address"] for l in ls if l["t1"] == AUCTION}:
            sales[a].append(k)

    def after_unsold(block):
        i = np.searchsorted(block_ts["ts"], midnight + second_of(block) + UNSOLD_SECONDS)
        return int(block_ts["block"][i]) if i < n_blocks else int(block_ts["block"][-1]) + 1

    usable = {}
    for (address, key), feed in feeds.items():
        usable[address, key] = public_feed(feed, sales[address], after_unsold) if address in auctioned else feed

    def released(block, kind):
        """Blocks between now and the last moment at which a new price would be public by now."""
        if not lags.get(kind):
            return 0
        return block - (int(block_ts["block"][np.searchsorted(block_ts["ts"], midnight + second_of(block) - lags[kind], side="right") - 1]))

    parsed, trades = {}, []
    for k, ls in logs.items():
        if k not in meta:
            continue
        moves = token_moves(ls, eth[k], weth)
        net, own = net_flows(moves), {meta[k]["sender"], meta[k]["contract"]}
        liqs = [decode(l, moves, weth) for l in ls if l["t1"] in LIQUIDATIONS]
        # Addresses that logged something are pools, tokens and protocols. Lending vaults log nothing, but
        # they are where the exact debt amount went to and the exact collateral amount came from, for good
        # (a bot's own wallet also receives the exact debt amount, as a flash loan, but passes it on).
        others = {l["address"] for l in ls} | {NULL} | {q["borrower"] for q in liqs}
        for q in liqs:
            for t, a, b, x in moves:
                if t == q["debt"] and abs(x - q["debt_amount"]) <= 1e-9 * x and net[b][t] > 0.99 * x:
                    others.add(b)
                if t == q["coll"] and abs(x - q["coll_amount"]) <= 1e-9 * x and net[a][t] < -0.99 * x:
                    others.add(a)
        parsed[k] = liqs, net, own, others - own
        trades += pool_trades(k[0], net, own | {NULL})
        # Receipt tokens that leave the borrower's own address for good are the protocol's cut, nobody's profit.
        borrowers = {q["borrower"] for q in liqs} - own
        for t, a, b, x in moves:
            if a in borrowers and b not in own and net[b][t] > 0.99 * x:
                net[b][t] -= x
    prices.learn(trades)

    out = []
    for (block, tx), (liqs, net, own, others) in parsed.items():
        m = meta[block, tx]
        price_of = lambda t: prices.get(t, block)
        eth_usd = price_of(weth) * 1e18
        paid, value, unpriced = {}, 0.0, False
        for who, flows in net.items():
            if who in others:
                continue
            usd = 0.0
            for t, x in flows.items():
                p = price_of(t)
                if p is not None:
                    usd += p * x
                elif who in own and x > 1000:
                    unpriced = True
            value += usd
            if who not in own and usd > 0:
                paid[who] = usd
        gross = debt_usd = 0.0
        for q in liqs:
            pc, pd = price_of(q["coll"]), price_of(q["debt"])
            if pc and pd:
                gross += pc * q["coll_amount"] - pd * q["debt_amount"]
                debt_usd += pd * q["debt_amount"]
            else:
                gross, debt_usd = float("nan"), float("nan")
        waits = [absorbed(q, block, tx) if q["kind"] == "compound3" else find_wait(
            q, reads[block, tx], usable if q["kind"] in AUCTION_USERS else feeds, price_of, block, tx,
            () if q["kind"] in AUCTION_USERS else auctioned, released(block, q["kind"])) for q in liqs]
        waits = [w for w in waits if w is not None]
        allowed = min(waits) * 86400 / n_blocks if waits else None
        wait = allowed
        # Without a known bonus there is no telling how much of the income is due to the liquidation.
        known = not unpriced and gross == gross and debt_usd < MAX_DEBT
        if not known:
            gross = debt_usd = float("nan")
        raw, value = value, min(value, max(gross, 0.0)) if known else None
        if allowed and known and value > 0:
            legs = [(prices.index(q[side], block), sign * (price_of(q[side]) or 0) * q[side + "_amount"])
                    for q in liqs for side, sign in (("coll", 1), ("debt", -1))]
            wait = min(allowed, worthwhile_seconds(value, legs, prices.series, second_of(block), allowed))
        failures = [since_failure(tries[loan_name(q)], block, tx) for q in liqs]
        if wait is not None:
            wait = min([wait] + [f * 86400 / n_blocks for f in failures if f is not None])
        out.append({"day": day, "block": block, "tx": tx, "kinds": sorted({q["kind"] for q in liqs}), "liquidations": len(liqs),
                    "contract": m["contract"], "sender": m["sender"], "gross": gross, "debt": debt_usd, "value": value, "all_income": raw,
                    "fee": m["fee"] * eth_usd, "paid": paid, "wait_s": wait, "allowed_s": allowed,
                    "auction": any(l["t1"] == AUCTION for l in logs[block, tx])})
    eth_mid = float(np.median(prices.series["ETH"]))
    contracts = {r["contract"]: r for r in rows(f"""select contract, count(*) txs, count(*) filter (status = 0) failed, sum(fee) * {eth_mid} fees,
        sum(fee) filter (status = 0) * {eth_mid} failed_fees from {src('txs')} group by 1""")}
    return {"day": day, "eth_usd": eth_mid, "block_seconds": 86400 / n_blocks, "txs": out, "contracts": contracts,
            "public_after_s": {k: v for k, v in lags.items() if v} if auctioned else None}


def landing_blocks(delay, block_seconds):
    return max(1, int(np.ceil(delay / block_seconds - 1e-9)))


def simulate(parts, weights, delays):
    """What a bot that lands `delay` seconds after the price update would have made, per year."""
    out = {}
    for d in delays:
        s = collections.Counter()
        days, caught = [], []
        for p in parts:
            w, blocks, net = weights[p["day"]], landing_blocks(d, p["block_seconds"]), 0.0
            for x in p["txs"]:
                if x["value"] is None or x["value"] <= x["fee"]:
                    continue
                if x["auction"]:
                    s["auctioned"] += w
                    s["auctioned_usd"] += w * x["value"]
                elif x["wait_s"] is None:
                    s["unknown_wait"] += w
                    s["unknown_wait_usd"] += w * (x["value"] - x["fee"])
                elif x["wait_s"] > blocks * p["block_seconds"] + 1e-6:  # a tie counts as lost
                    s["caught"] += w
                    net += x["value"] - x["fee"]
                    caught.append((x["value"] - x["fee"], p["day"], x["block"], x["tx"], x["contract"], "+".join(x["kinds"]), round(x["wait_s"], 1)))
                else:
                    s["missed"] += w
                    s["missed_usd"] += w * x["value"]
                    net -= FAIL_SHARE * x["fee"]
            s["net_usd"] += w * net
            days.append((p["day"], round(net, 2)))
        caught.sort(reverse=True)
        out[f"{d}s"] = {**s, "net_each_sampled_day": days, "largest_caught": caught[:12],
                        "net_usd_without_10_largest": s["net_usd"] - sum(c[0] * weights[c[1]] for c in caught[:10])}
    return out


def recipients(parts):
    """(services, wallets). A service (auction, fee collector) is paid by several contracts and takes a part.
    An address that gets nearly everything is the operator's own wallet, however many contracts pay into it."""
    seen, income = collections.defaultdict(list), collections.defaultdict(collections.Counter)
    for p in parts:
        for x in p["txs"]:
            if x["value"] and x["value"] > 1 and not x["auction"]:
                for who, usd in x["paid"].items():
                    seen[who].append((x["contract"], usd / x["value"]))
                    income[x["contract"]][who] += usd
    services, wallets = {}, {}
    for who, rows in seen.items():
        share, contracts = float(np.median([s for _, s in rows])), {c for c, _ in rows}
        if share >= 0.9:
            wallets.update({c: who for c in contracts if income[c].most_common(1)[0][0] == who})
        elif len(contracts) >= 2:
            services[who] = {"contracts": len(contracts), "median_share": round(share, 3)}
    return services, wallets


def auction_till(parts):
    """The address that collects the winning bids: the one paid most across all auctioned liquidations."""
    paid = collections.Counter()
    for p in parts:
        for x in p["txs"]:
            if x["auction"]:
                paid.update(x["paid"])
    return paid.most_common(1)[0][0] if paid else None


def combine(parts, weights, delays):
    services, wallets = recipients(parts)
    till, auctions = auction_till(parts), collections.Counter()
    total, kinds = collections.Counter(), collections.defaultdict(collections.Counter)
    bots = collections.defaultdict(collections.Counter)
    sizes, day_rows, values = collections.defaultdict(collections.Counter), [], []
    for p in parts:
        w, day = weights[p["day"]], collections.Counter()
        for x in p["txs"]:
            takers = {till} if x["auction"] else services
            bids = min(sum(v for a, v in x["paid"].items() if a in takers), max(x["value"] or 0, 0))
            row = {"transactions": 1, "liquidations": x["liquidations"], "fees": x["fee"], "bids": bids,
                   "value": x["value"] or 0.0, "not_valued": x["value"] is None, "income_not_valued": x["all_income"] if x["value"] is None else 0.0,
                   "gross": x["gross"] if x["gross"] == x["gross"] else 0.0, "debt": x["debt"] if x["debt"] == x["debt"] else 0.0}
            day.update(row)
            weighted = {k: w * v for k, v in row.items()}
            kinds["+".join(x["kinds"])].update(weighted)
            if x["auction"]:  # one contract runs the auction for every bidder
                auctions.update(weighted)
            else:
                bots[wallets.get(x["contract"], x["contract"])].update(weighted)
            size = 10 ** int(np.floor(np.log10(max(x["value"] or 0, 0.1))))
            sizes[size].update({k: w * v for k, v in row.items() if k in ("transactions", "value")})
        total.update({k: w * v for k, v in day.items()})
        houses = {x["contract"] for x in p["txs"] if x["auction"]}
        for c, r in p["contracts"].items():
            if c in houses:
                continue
            bots[wallets.get(c, c)].update({"all_fees": w * r["fees"], "all_txs": w * r["txs"], "all_failed": w * r["failed"]})
        day_rows.append({"day": p["day"], "stands_for_days": w, **{k: round(v, 2) for k, v in day.items()}})
    winners = sorted(({"operator": c, **b, "net": b["value"] - b["bids"] - b["fees"], "net_after_all_fees": b["value"] - b["bids"] - b["all_fees"]}
                      for c, b in bots.items()), key=lambda b: -b["net"])
    positive = [b["net"] for b in winners if b["net"] > 0]
    return {"unit": "USD per year (sampled days weighted)", "sampled_days": len(parts), "stands_for_days": sum(weights[p["day"]] for p in parts),
            "total": dict(total), "auctions": {**auctions, "paid_to": till,
                "public_after_s": {p["day"]: p["public_after_s"] for p in parts if p["public_after_s"]}}, "by_protocol": {k: dict(v) for k, v in kinds.items()},
            "by_value_from_usd": {str(k): dict(v) for k, v in sorted(sizes.items())},
            "operators": len(winners), "operators_positive": len(positive), "operators_over_10000": sum(n > 10000 for n in positive),
            "top3_share": sum(positive[:3]) / sum(positive) if positive else None, "winners": winners[:15],
            "services": services, "simulation": simulate(parts, weights, delays), "days": day_rows}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--chain", required=True, choices=list(MAJORS))
    p.add_argument("--data-dir", default="l2_data")
    p.add_argument("--delays", type=float, nargs="+", default=[0.2, 0.5, 1, 2, 5, 10, 30], help="seconds between the price update and landing")
    p.add_argument("--workers", type=int, default=3)
    p.add_argument("--out", help="write <out>.json")
    a = p.parse_args()
    weights = sample_days(load_scan(f"{a.data_dir}/{a.chain}_scan.jsonl"))
    missing = [d for d in weights if not os.path.exists(f"{a.data_dir}/{a.chain}_liq_tries_{d}.parquet")]
    if missing:
        raise SystemExit(f"run liq_fetch.py --chain {a.chain} --sample first; missing {', '.join(sorted(missing))}")
    with ProcessPoolExecutor(a.workers) as pool:
        parts = list(pool.map(analyse_day, [(a.chain, d, a.data_dir) for d in sorted(weights)]))
    text = json.dumps({"chain": a.chain, **combine(parts, weights, a.delays)}, indent=1, default=float)
    print(text)
    if a.out:
        with open(a.out + ".json", "w") as f:
            f.write(text)


if __name__ == "__main__":
    main()
