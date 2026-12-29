"""python -m unittest test_l2_backtest   (no network needed)"""
import unittest

import duckdb
import numpy as np

from l2_bids import KEPT_SENDS
from l2_backtest import Q96, ZERO, build_pool, combine_bots, pool_tokens, real_bots, route_profit, word

WETH, USDC, TKN = "0x" + "a" * 40, "0x" + "b" * 40, "0x" + "c" * 40
BOT, P1, MANAGER, USER = "0x" + "1" * 40, "0x" + "2" * 40, "0x" + "3" * 40, "0x" + "4" * 40
POOL_ID = "0x" + "9" * 64
E18 = 10 ** 18


def hexwords(*values):
    return "".join(f"{v % 2**256:064x}" for v in values)


class RouteMath(unittest.TestCase):
    def test_words_round_trip(self):
        con = duckdb.connect()
        data = hexwords(5 * E18, -7, 3 * 2**96, -887272)
        got = con.execute(f"select {word(0)}, {word(1, True)}, {word(2, bits=160)}, {word(3, True, 32)} from (select '{data}' as data)").fetchone()
        self.assertEqual(got, (5e18, -7.0, 3 * Q96, -887272.0))

    def test_best_size_beats_brute_force_on_random_routes(self):
        rng = np.random.default_rng(0)
        found = 0
        for _ in range(300):
            k = rng.integers(2, 4)
            r = [(rng.uniform(1, 100), rng.uniform(1, 100), rng.choice([1e-4, 5e-4, 3e-3])) for _ in range(k)]
            rate = np.prod([b / a for a, b, _ in r])
            r[-1] = (r[-1][0], r[-1][1] / rate * rng.uniform(0.97, 1.05), r[-1][2])  # near parity
            caps = rng.uniform(0.01, 2, k)
            def out(x, capped):
                start, ok = x, np.ones_like(x, bool)
                for (a, b, f), c in zip(r, caps):
                    ok &= x <= c * (1 + 1e-9)
                    x = (1 - f) * x * b / (a + (1 - f) * x)
                return np.where(ok | (not capped), x - start, 0).max()
            xs = np.linspace(0, 5, 200001)
            for capped in (False, True):
                legs = [tuple(np.array([v]) for v in (a, b, f, c)) for (a, b, f), c in zip(r, caps)]
                got = route_profit(legs, capped)[0]
                brute = max(out(xs, capped), 0)
                self.assertGreaterEqual(got, brute - 1e-12)
                # At a cap the optimum can fall between grid points: at most one step at the initial slope (<= 5%).
                self.assertLessEqual(got - brute, 0.06 * (xs[1] - xs[0]))
                found += got > 0
        self.assertGreater(found, 100)


class Pools(unittest.TestCase):
    def test_v3_fee_and_liquidity_are_recovered(self):
        liq, fee, p, rows = 1e21, 0.003, 1.0, []
        for i in range(30):
            q = p * (1.0005 if i % 3 else 0.9991)
            a0, a1 = liq * (1 / q - 1 / p), liq * (q - p)
            a0, a1 = (a0 / (1 - fee), a1) if a0 > 0 else (a0, a1 / (1 - fee))
            p = q
            rows.append((i, True, a0, a1, p, liq, np.floor(2 * np.log(p) / np.log(1.0001)), 0, 0))
        rows.append((30, False, 0, 0, 0, 5e20, 0, -60000, 60000))  # in-range mint
        rows.append((31, False, 0, 0, 0, 5e20, 0, 30000, 60000))   # out-of-range mint
        cols = ("block", "is_swap", "a0", "a1", "p", "liq", "tick", "lo", "hi")
        ev = {c: np.array([r[i] for r in rows]) for i, c in enumerate(cols)}
        ev["kind"], ev["fee"] = np.array(["cl"] * len(rows)), np.full(len(rows), np.nan)
        pool = build_pool(ev, 0, len(rows))
        self.assertAlmostEqual(pool.fee[-1], fee, places=9)
        self.assertAlmostEqual(pool.r1[-1] / pool.r0[-1], p * p, places=9)
        self.assertAlmostEqual(np.sqrt(pool.r0[-1] * pool.r1[-1]) / 1.5e21, 1, places=9)


class PoolTokens(unittest.TestCase):
    def tokens(self, *groups, **kw):
        """Each group is (number of swaps, [(token, into_pool, amount in units of the swap)])."""
        con = duckdb.connect()
        con.execute("create table t(pool varchar, kind varchar, token varchar, into_pool boolean, amount double, data varchar, n int)")
        size = 0
        for count, moves in groups:
            for _ in range(count):
                size += 1
                for token, into, amount in moves:
                    con.execute("insert into t values (?, 'v4_swap', ?, ?, ?, ?, 1)",
                                [POOL_ID, token, into, amount * size, hexwords(-10 * size, 70 * size)])
        return pool_tokens(con, "t", WETH, **kw)[POOL_ID]

    def test_v4_pools(self):
        out = (TKN, False, 70)
        self.assertEqual(self.tokens((9, [(USDC, True, 10), out])), (USDC, TKN, False))
        self.assertEqual(self.tokens((9, [out])), (WETH, TKN, True))  # nothing else moves: native ETH
        self.assertEqual(self.tokens((9, [(USDC, True, 9), out])), (None, TKN, False))  # 10% transfer tax
        self.assertEqual(self.tokens((9, [out]), created={POOL_ID: USDC}), (None, TKN, False))
        # tokens that only pass through some of the transactions do not hide native ETH
        through = [(WETH, True, 3), (WETH, False, 3), out], [(USDC, True, 4), (USDC, False, 4), out]
        self.assertEqual(self.tokens((6, [out]), (2, through[0]), (2, through[1])), (WETH, TKN, True))
        # WETH in every swap, split over two transfers
        self.assertEqual(self.tokens((9, [(WETH, True, 8), (WETH, True, 2), out])), (WETH, TKN, False))


class Bids(unittest.TestCase):
    def test_transfers_inside_reverted_calls_are_ignored(self):
        con = duckdb.connect()
        con.execute("create table calls(block int, tx int, src varchar, dst varchar, eth double, type varchar, path varchar, ok boolean)")
        for path, eth, ok, tx in [("4,1", 0, False, 1), ("4,1,0", 1, True, 1), ("4,10", 2, True, 1), ("4", 3, True, 1), ("4,1,0", 4, True, 2)]:
            con.execute("insert into calls values (1, ?, 'a', 'b', ?, 'call', ?, ?)", [tx, eth, path, ok])
        self.assertEqual(sorted(r[4] for r in con.execute(KEPT_SENDS).fetchall()), [2, 3, 4])


class RealBots(unittest.TestCase):
    def run_tx(self, moves, eth_into_v4=0, fee=0.001, failed=0):
        """moves: (token, who, net in units). One transaction with two swaps, sent to BOT."""
        con = duckdb.connect()
        con.execute("create table s(block int, tx int, log int, address varchar, kind varchar, data varchar, t2 varchar, t3 varchar, t4 varchar)")
        con.execute("insert into s values (1, 0, 0, ?, 'v3_swap', '', '', '', '')", [P1])
        con.execute("insert into s values (1, 0, 1, ?, 'v4_swap', ?, ?, '', '')",
                    [MANAGER, hexwords(-int(eth_into_v4 * E18), 0, 0, 0, 0, 0), POOL_ID])
        con.execute("create table f(block int, tx int, token varchar, who varchar, net double, gross double)")
        for token, who, net in moves:
            con.execute("insert into f values (1, 0, ?, ?, ?, ?)", [token, who, net * E18, 10 * E18])
        con.execute("create table t(block int, tx int, sender varchar, contract varchar, value double, fee double, gas bigint, status int)")
        con.execute("insert into t values (1, 0, ?, ?, 0, ?, 1, 1)", [USER, BOT, fee])
        for i in range(failed):
            con.execute("insert into t values (1, ?, ?, ?, 0, ?, 1, 0)", [i + 1, USER, BOT, fee])
        part = real_bots(con, "s", "f", "t", {WETH: 1e-18, USDC: 1e-18}, {POOL_ID: (WETH, TKN, True)}, WETH)
        return combine_bots([part], 1)["dedicated_bots"]

    def test_unwrapping_to_pay_a_native_pool_is_not_profit(self):
        # Buys TKN with 1 ETH in V4, sells it for 1.01 WETH. The unwrap shows as WETH sent to 0x0.
        r = self.run_tx([(WETH, P1, -1.01), (WETH, BOT, 0.01), (WETH, ZERO, 1.0), (TKN, P1, 5), (TKN, MANAGER, -5)], 1.0)
        self.assertAlmostEqual(r["gain_per_day"], 0.01)

    def test_paying_with_own_eth_is_not_profit(self):
        r = self.run_tx([(WETH, P1, -1.01), (WETH, BOT, 1.01), (TKN, P1, 5), (TKN, MANAGER, -5)], 1.0)
        self.assertAlmostEqual(r["gain_per_day"], 0.01)

    def test_profit_paid_away_is_not_kept(self):
        # Same trade, but 75% of the profit is unwrapped and paid out as a bid.
        r = self.run_tx([(WETH, P1, -1.01), (WETH, BOT, 0.0025), (WETH, ZERO, 1.0075), (TKN, P1, 5), (TKN, MANAGER, -5)], 1.0)
        self.assertAlmostEqual(r["gain_per_day"], 0.01)
        self.assertAlmostEqual(r["kept_per_day"], 0.0025)

    def test_failed_attempts_are_charged(self):
        r = self.run_tx([(WETH, P1, -1.01), (WETH, BOT, 0.01), (TKN, P1, 5), (TKN, MANAGER, -5)], 1.0, failed=12)
        self.assertAlmostEqual(r["net_upper_per_day"], 0.01 - 13 * 0.001)

    def test_ordinary_swap_is_not_an_arbitrage(self):
        r = self.run_tx([(WETH, P1, 1.0), (WETH, USER, -1.0), (TKN, P1, -5), (TKN, MANAGER, 5), (USDC, MANAGER, -9), (USDC, USER, 9)])
        self.assertEqual(r["contracts"], 0)


if __name__ == "__main__":
    unittest.main()
