# Backtest results: flash-loan liquidations on Base and Arbitrum

**Liquidations pay well, but not for a newcomer.** Liquidators took about $30M on Base and $3.5M on
Arbitrum in a year. A bot that lands 2 seconds after a loan opens would have made most of its money in
January and February 2026. Since March it comes out near zero in the main estimate.

Period: 22 Dec 2025 to 21 Dec 2026. All amounts are USD for the year, estimated from 19 sampled days per
chain. Busy days are sampled most heavily, and each day is weighted by the days it stands for.

## 1. How much money there is

| | Base | Arbitrum |
|---|---|---|
| Liquidations | about 104,000 | about 32,000 |
| Median day | 38 | 11 |
| Left for liquidators after swaps, before fees and bids | $30.1M | $3.5M |
| Share of it earned on the 20 busiest days | 72% | 90% |
| Sold in Chainlink's price auction | $12.8M | $1.3M |
| Part of that which went to the auction's collector | 78% | 98% |

- On Base nearly all of it ($26.7M) is Morpho loans. On Arbitrum most ($2.9M) is Aave.
- **Auctions now decide most of it.** Chainlink sells the right to use a new price first. The winner
  liquidates in the same transaction; everybody else sees that price 2 to 4 seconds later. No auctions
  appear in the January and early February samples. Since March they cover about two thirds of the money on both chains.
- What is not auctioned goes quickly: since March 96% of it on Base and 69% on Arbitrum was taken in the
  first possible block.

## 2. What a new bot would have made

Net of transaction fees and failed attempts, by how long after the opening its transaction lands.

| Lands after | Base, year | of which since March | Arbitrum, year | of which since March |
|---|---|---|---|---|
| 0.2 s | $665k | $115k | $617k | $195k |
| 0.5 s | $608k | $58k | $298k | $110k |
| 1 s | $559k | $9k | $254k | $86k |
| **2 s** | **$515k** | **-$35k** | **$176k** | **$36k** |
| 5 s | $116k | -$72k | $122k | $17k |
| 10 s | -$21k | -$87k | $91k | $7k |

- **Main uncertainty:** the exact moment an auctioned price becomes public is inferred from when ordinary
  liquidations start. With more generous readings, the 2-second result since March is up to $332k on Base
  and $70k on Arbitrum. At 5 seconds it is at most $55k and $19k.
- Base had 2-second blocks early in the year, so its January and February results do not change below 2 s.
- Servers, development and the risk of bugs are not deducted.
- One event on 5 February makes up about $32k of the Arbitrum result.

## 3. Who wins now

| | Base | Arbitrum |
|---|---|---|
| Operators outside the auctions that made a profit | 470 of 764 | 200 of 293 |
| Made over $10,000 | 58 | 24 |
| Share of all profits held by the top 3 | 52% | 48% |
| Best operator, after all its fees | $2.9M | $484k |

An operator is a wallet, or a contract when no single wallet collects its profit. Some also run other strategies,
and their fees include those.

## Method

1. `liq_scan.py` counts liquidations on all 365 days: Aave V2/V3, Morpho Blue, Compound V2 and V3, Euler,
   Fluid and their forks.
2. `liq_fetch.py` downloads the sampled days from the AWS public blockchain dataset.
3. `liq_backtest.py` works out for each liquidation what its maker really kept, and how long it had been open.
   An opening starts at the latest of these moments:
   - every price feed the transaction read was as bad as at the liquidation, and public
   - the trade was worth at least half its final value
   - the last failed attempt on the same loan, since that shows it could not be had yet
   - for Compound V3, the protocol took over the position
4. The bot gets a liquidation only if it lands before the actual winner. A tie counts as lost and costs a failed attempt.

## Limits

- 19 days stand for the year. The busiest five are counted in full; the rest are estimates.
- Failed attempts are only recognised when they name the borrower or vault in their call data.
- Bids for priority on Arbitrum (Timeboost) that are paid outside the transaction are not visible.
- Income is capped at the liquidation bonus. Profit of market makers who buy the collateral is partly included.
- A bot that lands in a gap is assumed to get the same swap prices as the real winner.
- Aave V4 and protocols not listed above are missing. Ethereum was not tested.
