# Backtest results: Uniswap V2 / Sushiswap V2 arbitrage

**Not profitable in either period tested.** The gaps are real, but other bots close them inside
the same block or the next one.

| | 4-10 Apr 2024 (7 days) | 14-27 Dec 2026 (14 days) |
|---|---|---|
| Pairs active on both exchanges | 260 | 348 |
| Median base fee | 17.7 gwei | 0.088 gwei |
| ETH price (from the USDC pool) | $3,542 | $1,574 |
| **Visible**: open at the end of a block, profitable after gas | 27, 0.189 ETH ($669) | 115, 0.151 ETH ($238) |
| ...of which closed by the end of the next block | 25 of 27 | 104 of 115 |
| **Uncontested**: still open one block later | 2, 0.0014 ETH ($5) | 11, 0.0063 ETH ($10) |
| Arbitrages others executed between the two pools, gross | 643, up to 120 ETH | 2,280, 7.9 ETH |

- "Visible" assumes you win every race and pay builders nothing. It is a ceiling, not a forecast.
- "Uncontested" is closest to what a simple bot that reacts to finished blocks would have earned.
- With gas cut to 200k units (the contract measures 494k), visible becomes 0.443 / 0.153 ETH and
  uncontested 0.0157 / 0.0074 ETH. The conclusion does not change.

## Method

Every Sync/Swap event is replayed, giving exact reserves after each transaction. For each state the
best trade size is computed in closed form (checked against Uniswap's integer math), minus both 0.3%
fees and gas at the actual base fee of the block the trade would land in. Each gap counts once.

## Limits

- Only pools with at least one event in the period are covered. For 333 / 470 Sushiswap pools the
  Uniswap pool was silent or does not exist; Sushiswap pools with no events are not seen at all.
- "Arbitrages others executed" excludes sandwich attacks that move both pools, but not every variant.
  In April one 52 ETH item still looks like part of one; without the ten largest the total is 36 ETH.
  It is gross: gas and builder payments are not deducted.
- Flash loans are assumed free and always available. Failed transactions are not charged.
- Uniswap V3/V4, Curve, other chains and multi-step routes are not tested.
- Two periods, three weeks in total. More days can be added with `fetch.py`.
