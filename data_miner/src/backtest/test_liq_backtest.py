"""python -m unittest test_liq_backtest   (no network needed)"""
import unittest

import numpy as np

from l2_backtest import MAJORS
from liq_backtest import DEPOSIT, NULL, TRANSFER, Feed, Prices, combine, decode, find_wait, landing_blocks, load_feeds, public_after, public_feed, recipients, since_failure, since_public, token_moves, worthwhile_seconds
from liq_fetch import named
from liq_scan import LIQUIDATIONS, ORACLES, sample_days

WETH, USDC = list(MAJORS["base"])[:2]
TKN, VAULT, BOT, USER, POOL = ("0x" + c * 40 for c in "abcde")
TOPIC = {v: k for k, v in LIQUIDATIONS.items()}


def pad(address):
    return "0x" + "0" * 24 + address[2:]


def hexwords(*values):
    return "".join(f"{v if isinstance(v, int) else int(v, 16):064x}" for v in values)


def log(address, t1, *topics, data=""):
    return {"address": address, "t1": t1, **{f"t{i + 2}": t for i, t in enumerate((list(topics) + [None] * 3)[:3])}, "data": data}


class Decode(unittest.TestCase):
    def test_aave_names_its_tokens(self):
        q = decode(log(POOL, TOPIC["aave"], pad(TKN), pad(USDC), pad(USER), data=hexwords(100, 7, BOT, 0)), [], WETH)
        self.assertEqual((q["borrower"], q["coll"], q["coll_amount"], q["debt"], q["debt_amount"]), (USER, TKN, 7, USDC, 100))

    def test_morpho_tokens_come_from_transfers(self):
        moves = [(TKN, POOL, BOT, 70), (USDC, BOT, POOL, 100), (USDC, NULL, BOT, 70)]
        q = decode(log(POOL, TOPIC["morpho"], pad(TKN), pad(BOT), pad(USER), data=hexwords(100, 1, 70, 0, 0)), moves, WETH)
        self.assertEqual((q["borrower"], q["coll"], q["debt"]), (USER, TKN, USDC))

    def test_both_compound_layouts(self):
        moves = [(USDC, BOT, POOL, 100), (TKN, VAULT, BOT, 70)]
        plain = log(POOL, TOPIC["compound2"], data=hexwords(BOT, USER, 100, VAULT, 9))
        indexed = log(POOL, TOPIC["compound2"], pad(BOT), pad(USER), pad(VAULT), data=hexwords(100, 9))
        for event in (plain, indexed):
            q = decode(event, moves, WETH)
            self.assertEqual((q["borrower"], q["coll"], q["coll_amount"], q["debt"]), (USER, TKN, 70, USDC))


class Flows(unittest.TestCase):
    def test_wrapping_is_counted_once_and_native_eth_counts_as_weth(self):
        deposit = [log(WETH, DEPOSIT, pad(BOT), data=hexwords(5))]
        mint = log(WETH, TRANSFER, pad(NULL), pad(BOT), data=hexwords(5))
        self.assertEqual(token_moves(deposit, [], WETH), [(WETH, NULL, BOT, 5)])
        self.assertEqual(token_moves(deposit + [mint], [], WETH), [(WETH, NULL, BOT, 5)])
        self.assertEqual(token_moves([], [(BOT, USER, 2.0)], WETH), [(WETH, BOT, USER, 2e18)])

    def test_unknown_token_is_priced_by_its_swaps(self):
        prices = Prices("base", {"ETH": np.full(86400, 2000.0), "BTC": np.full(86400, 90000.0)}, lambda b: 0)
        prices.learn([(10, TKN, 1e18, USDC, 3e6), (50, TKN, 1e18, USDC, 4e6)])
        self.assertAlmostEqual(prices.get(TKN, 12) * 1e18, 3)
        self.assertAlmostEqual(prices.get(TKN, 49) * 1e18, 4)
        self.assertAlmostEqual(prices.get(WETH, 12) * 1e18, 2000)


class Waiting(unittest.TestCase):
    feed = Feed([(1, 0, 2100), (10, 0, 2000), (20, 0, 1900), (30, 0, 1950), (40, 0, 1980)])

    def test_time_since_the_price_was_first_this_bad(self):
        self.assertEqual(self.feed.wait(21, 0, False), 1)     # new low one block ago
        self.assertEqual(self.feed.wait(35, 0, False), 15)    # rose since, but was already bad at block 20
        self.assertEqual(self.feed.wait(45, 0, False), 25)
        self.assertEqual(self.feed.wait(20, 5, False), 0)     # same block, later transaction
        self.assertIsNone(self.feed.wait(20, 0, True))        # when a rising price hurts: bad since before the data
        self.assertEqual(self.feed.wait(31, 0, True), 1)
        self.assertIsNone(self.feed.wait(1, 0, False))

    def test_both_chainlink_layouts(self):
        t1 = next(t for t, k in ORACLES.items() if k == "chainlink")
        row = {"address": "f", "t1": t1, "block": 1, "tx": 1}
        feeds = load_feeds([{**row, "t2": hex(2000), "data": "0" * 64}, {**row, "block": 2, "t2": None, "data": f"{1990:064x}" + "0" * 128}])
        self.assertEqual(feeds["f", ""].values, [2000, 1990])

    def test_every_feed_must_be_bad(self):
        eth = Feed([(1, 0, 2100 * 10 ** 8), (10, 0, 2000 * 10 ** 8)])
        tkn = Feed([(1, 0, 4 * 10 ** 8), (18, 0, 3 * 10 ** 8)])
        dollar = Feed([(1, 0, 10 ** 8), (19, 0, 10 ** 8 - 1)])
        feeds, price = {("f1", ""): eth, ("f2", ""): tkn, ("f3", ""): dollar}, {TKN: 3e-18, USDC: 1e-6, WETH: 2000e-18}.get
        liq = {"coll": TKN, "debt": USDC}
        self.assertEqual(find_wait(liq, ["f1", "f2", "f3"], feeds, price, 20, 0), 2)
        self.assertEqual(find_wait(liq, ["f1"], feeds, price, 20, 0), 10)
        self.assertIsNone(find_wait(liq, [], feeds, price, 20, 0))


    def test_waiting_for_the_price_to_recover_is_not_an_opening(self):
        series = {"ETH": np.array([100.0, 90, 90, 96, 97, 100, 100])}
        legs = [("ETH", 1000.0), ("", -950.0)]  # worth 50 at the end; 10 when ETH was 4% lower
        self.assertEqual(worthwhile_seconds(50, legs, series, 6, 5), 1)
        self.assertEqual(worthwhile_seconds(500, legs, series, 6, 5), 5)


    def test_auctioned_prices_count_from_the_moment_they_are_public(self):
        self.assertEqual(public_after([3] * 15 + [2] * 5 + [4] * 9 + [40] * 40, 2), 3)
        self.assertEqual(public_after([3] * 5, 2), 2)  # too few to tell
        self.assertEqual(since_public(wait=12, newest=12, released=9), 3)
        self.assertEqual(since_public(wait=40, newest=12, released=9), 31)
        self.assertEqual(since_public(wait=40, newest=5, released=9), 0)

    def test_auctioned_price_counts_from_its_sale_or_after_31_seconds(self):
        feed = Feed([(100, 1, 50), (200, 1, 40), (210, 1, 30)])  # one block a second
        public = public_feed(feed, [(103, 7)], lambda block: block + 31)
        self.assertEqual(list(zip(public.keys, public.values)), [((103, 7), 50), ((231, -1), 40), ((241, -1), 30)])
        self.assertEqual(public.wait(243, 0, bad_if_up=False), 2)
        sold = public_feed(feed, [(103, 7), (212, 4)], lambda block: block + 31)  # the sale releases the newest price
        self.assertEqual(list(zip(sold.keys, sold.values)), [((103, 7), 50), ((212, 4), 30)])

    def test_a_failed_attempt_shows_the_loan_was_not_open_yet(self):
        tries = [(100, 4), (107, 2), (110, 9)]
        self.assertEqual(since_failure(tries, 110, 5), 3)   # the one at (110, 9) came second in the race
        self.assertEqual(since_failure(tries, 110, 12), 0)
        self.assertIsNone(since_failure(tries, 100, 4))

    def test_addresses_are_found_anywhere_in_call_data(self):
        a, b = "ab" * 20, "cd" * 20
        self.assertEqual(named("0x12345678" + "00" * 3 + a.upper() + "ff", {a, b}), {a})
        self.assertEqual(named(None, {a}), set())


def tx(value, wait, auction=False, contract=BOT, paid=None):
    return {"kinds": ["aave"], "liquidations": 1, "contract": contract, "gross": 0.0, "debt": 0.0, "value": value, "all_income": value or 0.0,
            "fee": 1.0, "paid": paid or {}, "wait_s": wait, "auction": auction, "block": 1, "tx": 1}


class Totals(unittest.TestCase):
    def test_simulation_and_weights(self):
        part = {"day": "d", "block_seconds": 0.5, "public_after_s": None, "contracts": {}, "txs": [tx(101.0, 0), tx(51.0, 1.5), tx(11.0, None), tx(0.5, 9), tx(None, 9)]}
        r = combine([part], {"d": 10}, [1, 2])
        self.assertAlmostEqual(r["simulation"]["1s"]["net_usd"], 10 * (50 - 0.4))   # lands after 2 blocks: takes the second
        self.assertAlmostEqual(r["simulation"]["2s"]["net_usd"], 10 * -0.8)         # after 4 blocks: loses both
        self.assertAlmostEqual(r["simulation"]["1s"]["unknown_wait_usd"], 100)
        self.assertAlmostEqual(r["total"]["value"], 10 * 163.5)
        self.assertEqual([landing_blocks(d, 2.0) for d in (0.2, 2, 5)], [1, 1, 3])

    def test_auctioned_liquidations_are_not_for_the_fast(self):
        part = {"day": "d", "block_seconds": 0.5, "public_after_s": {"aave": 3}, "contracts": {"house": {"fees": 9, "txs": 1, "failed": 0}},
                "txs": [tx(100.0, 60, True, "house", {"till": 95.0, "bidder": 5.0}), tx(20.0, 0, paid={"wallet": 20.0})]}
        r = combine([part], {"d": 1}, [1])
        self.assertEqual(r["auctions"]["bids"], 95)
        self.assertEqual(r["simulation"]["1s"]["auctioned_usd"], 100)
        self.assertAlmostEqual(r["simulation"]["1s"]["net_usd"], -0.4)
        self.assertEqual([b["operator"] for b in r["winners"]], ["wallet"])

    def test_wallet_is_whoever_a_contract_pays_most(self):
        txs = [tx(100.0, 0, contract="c", paid={"wallet": 99.0}), tx(2.0, 0, contract="c", paid={"other": 2.0})]
        self.assertEqual(recipients([{"txs": txs}])[1], {"c": "wallet"})

    def test_sample_covers_every_day_once(self):
        scans = {f"d{i:03}": {"day": f"d{i:03}", "kinds": {"aave": i}} for i in range(300)}
        w = sample_days(scans)
        self.assertAlmostEqual(sum(w.values()), 300)
        self.assertTrue(all(w[f"d{i}"] == 1 for i in range(295, 300)))


if __name__ == "__main__":
    unittest.main()
