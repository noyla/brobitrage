"""python -m unittest test_backtest   (no network needed)"""
import random
import unittest

from backtest import USDC, WETH, best_direction, best_trade, find_gaps, pair_address, timeline


def swap(x, r_in, r_out):
    """Integer math exactly as in UniswapV2Library.getAmountOut."""
    return x * 997 * r_out // (r_in * 1000 + x * 997)


def ev(block, tx, log, is_sync, *data, h="0xh"):
    return (block, tx, log, h, is_sync, list(data))


class Backtest(unittest.TestCase):
    def test_known_pair_addresses(self):
        self.assertEqual(pair_address("uni", USDC, WETH), "0xb4e16d0168e52d35cacd2c6185b44281ec28c9dc")
        self.assertEqual(pair_address("sushi", WETH, USDC), "0x397ff1542f962076d0bfe58ea045ffa2d347aca0")

    def test_best_trade_matches_contract_math_and_is_optimal(self):
        rng = random.Random(1)
        for _ in range(300):
            a = (rng.randint(10**18, 10**21), rng.randint(10**20, 10**24))
            b = (a[0] * rng.randint(50, 200) // 100, a[1] * rng.randint(50, 200) // 100)
            real = lambda x: swap(swap(x, *a), b[1], b[0]) - x
            size, profit = best_trade(a, b)
            if size:
                self.assertAlmostEqual(real(int(size)) / 1e18, profit / 1e18, places=9)
                self.assertGreaterEqual(real(int(size)), real(int(size * 0.98)))
                self.assertGreaterEqual(real(int(size)), real(int(size * 1.02)))
            else:
                self.assertLessEqual(real(a[0] // 10**6), 0)

    def test_gap_inside_fees_is_not_profit(self):
        self.assertEqual(best_direction((1e20, 1e23), (1e20, 1.005e23))[2], 0)
        self.assertGreater(best_direction((1e20, 1e23), (1e20, 1.01e23))[2], 0)

    def test_timeline_recovers_initial_reserves_and_spots_arbs(self):
        pair = {"base": "0x1", "token": "0x2", "uni": "u", "sushi": "s"}
        out = swap(1000, 10**6, 2 * 10**6)
        back = swap(out, 10**6, 10**6)
        pools = {"u": [ev(5, 1, 1, True, 10**6 + 1000, 2 * 10**6 - out), ev(5, 1, 2, False, 1000, 0, 0, out)],
                 "s": [ev(5, 1, 3, True, 10**6 - back, 10**6 + out), ev(5, 1, 4, False, 0, out, back, 0)]}
        points, arbs = timeline(pair, pools)
        self.assertEqual(points[0], (4, 0, (10**6, 2 * 10**6), (10**6, 10**6)))
        self.assertEqual(points[-1], (5, 1, (10**6 + 1000, 2 * 10**6 - out), (10**6 - back, 10**6 + out)))
        self.assertEqual(arbs, [(5, 1, "0xh", back - 1000)])

    def test_sandwich_is_not_an_arbitrage(self):
        pair = {"base": "0x1", "token": "0x2", "uni": "u", "sushi": "s"}
        def both(tx, uni_base, sushi_base):  # swaps of `base` into (+) or out of (-) each pool
            rows = []
            for log, x in ((1, uni_base), (3, sushi_base)):
                swap_data = (x, 0, 0, 7) if x > 0 else (0, 7, -x, 0)
                rows.append([ev(5, tx, log, True, 1000, 1000), ev(5, tx, log + 1, False, *swap_data)])
            return rows
        push, unwind = both(1, 10, 10), both(3, 5, -50)
        pools = {"u": push[0] + unwind[0], "s": push[1] + unwind[1]}
        points, arbs = timeline(pair, pools)
        self.assertEqual(arbs, [])
        self.assertEqual([p[:2] for p in points if p[0] == 5], [(5, 3)])
        # Without the opening leg the same transaction is a normal arbitrage
        self.assertEqual(len(timeline(pair, {"u": unwind[0], "s": unwind[1]})[1]), 1)

    def test_one_gap_is_counted_once(self):
        flat, gap = (1e20, 1e23), (1e20, 1.1e23)
        points = [(1, flat, flat), (2, flat, gap), (3, flat, gap), (7, flat, flat), (9, flat, gap)]
        gaps = find_gaps(points, 1e-18, lambda b: 0.001, 10)
        self.assertEqual([(g["block"], g["blocks_open"]) for g in gaps], [(2, 5), (9, 2)])


if __name__ == "__main__":
    unittest.main()
