# Backtest results: Base and Arbitrum, Uniswap V2/V3/V4 and similar pools

**There is real money on Base, but a bot like this one would not get it.** If the trade
lands one block (a fraction of a second) later than the best case, over 90% of the simulated profit is gone.

Data: Base 15-19 Dec 2026 (5 days), Arbitrum 15-21 Dec 2026 (7 days). Dollar values use the median
ETH price of each period ($1,442 and $1,462).

## 1. What this bot would have earned

Two-pool routes and three-pool routes through WETH, best trade size, after pool fees and gas.
Average per day, by how long the trade takes to land after the gap appears.

| Base: lands after | Won | Failed | Net per day | | Arbitrum: lands after | Won | Failed | Net per day |
|---|---|---|---|---|---|---|---|---|
| 1 block (0.2 s), never beaten | 10,933 | 0 | $523 | | 1 block (0.3 s), never beaten | 503 | 0 | $74 |
| 2 blocks (0.4 s) | 3,796 | 7,137 | $31 | | 2 blocks (0.6 s) | 155 | 348 | $7 |
| 5 blocks (1 s) | 2,756 | 8,177 | $15 | | 5 blocks (1.4 s) | 78 | 426 | $0 |
| 10 blocks (2 s) | 2,175 | 8,758 | $10 | | 10 blocks (3 s) | 62 | 441 | $0 |
| 25 blocks (5 s) | 1,552 | 9,380 | $2 | | 25 blocks (7 s) | 50 | 453 | $0 |

**Correction (29 Dec 2026):** an earlier version of this table said Base blocks take 2 seconds and labelled
its delays 2 to 10 seconds. Base had moved to 0.2 s blocks before this period, so those delays were really
0.2 to 1 second. Block time is now measured from the data.

- The first row is a ceiling: it assumes you land first in the next block every time and bid nothing.
- With the trade size capped to the liquidity we can see for certain, the 2-block rows are $21 and $5.
- Servers, node access and development are not deducted. $31 a day has to pay for all of them.

## 2. What real bots earned

Circular trades found on chain, whoever made them. "Dedicated bots" are contracts that do little else.
Their fees include failed attempts and transactions that found nothing.

| Dedicated bots, per day | Base | Arbitrum |
|---|---|---|
| Contracts seen in the period | 754 | 85 |
| Circular trades | 72,229 | 2,788 |
| Gross gain | $14,360 | $421 |
| Transaction fees | $8,551 | $333 |
| **Left, before bids** | **$5,809** | **$88** |
| Contracts that were positive | 457 (61%) | 33 (39%) |
| Median contract | $0.07 | -$0.04 |
| Contracts above about $14 a day | 61 | 3 |
| Share of all positive results held by the top 3 | 46% | 77% |

Logs do not show bids paid in native ETH, so `l2_bids.py` measures them from transaction traces. Two
Base days were checked, in ETH:

| Dedicated bots, whole day | 15 Dec | 17 Dec |
|---|---|---|
| Gross gain | 9.48 | 6.71 |
| Transaction fees | 5.01 | 4.94 |
| Bids to shared recipients | 2.33 | 0.41 |
| **Left for all of them together** | **2.14** | **1.36** |
| Contracts, and how many made over 0.05 ETH (about $70) | 329, 8 | 343, 6 |
| Median contract | 0.00007 | 0.0001 |

- Trades that carry a bid pay away about two thirds of the gain (median 69% and 67%). Nearly all of it goes
  to one address, `0x743be0db30148336a3db479f19d4e1828b293869`, which looks like an order-flow auction.
- The bot with the highest gross gain in the period, `0xe143...4eb5`, paid away 74% and 64% on those days.

## Method

- `l2_fetch.py` reads swap events, token transfers and fees from the AWS public blockchain dataset.
- Pools: Uniswap V2/V3/V4, Solidly (volatile), PancakeSwap V3 and Algebra. Tokens and fees are inferred
  from the data, so no RPC node is needed. On Base 15 Dec, pools priced this way carried 93% of swaps;
  on Arbitrum 91-95% on the two days checked.
- A gap counts once, from when it opens until it closes. A failed attempt costs 40% of the gas.
- A circular trade has two or more swaps, sends no ETH in, adds no liquidity, and leaves nobody but the
  pools short of any token except WETH. Gain is measured on the pools' side, including native ETH.

## Limits

- Five days on Base and seven on Arbitrum, all in one week. Other weeks can look different.
- Pools are treated as constant product inside the current price range; larger trades are approximate.
- Pool state is unknown each day until a pool's first event. Stable-curve pools and pools with fewer
  than 20 swaps are not priced.
- Tokens whose gap stays open for 5 minutes or more are dropped: transfer taxes, or collapsed tokens whose
  pools hold far less than modelled. With a 1-hour limit, two such gaps would add $980 a day on Base.
- Arbitrum's express-lane auction (Timeboost) costs are not included, so real bots there kept less.
- Bots may also earn from trades that are not circular, such as against centralised exchanges.
- Gross gain from logs is slightly high: on the two traced days it was 7% and 1% above the traces. One
  cause is V4 pools whose hooks take a cut that logs do not show.
