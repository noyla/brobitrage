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
  liquidates in the same transaction, usually 2 to 3 seconds after the price was published. From that block on
  everybody can use it. If nobody buys it, everybody can use it 30 to 31 seconds after it was published. The samples
  before March contain almost no auctions ($9). Since March they cover about two thirds of the money on both chains.
- What is not auctioned goes quickly: since March 92% of it on Base and 57% on Arbitrum was taken in the
  first possible block.

## 2. What a new bot would have made

Net of transaction fees and failed attempts, by how long after the opening its transaction lands.

| Lands after | Base, year | of which since March | Arbitrum, year | of which since March |
|---|---|---|---|---|
| 0.2 s | $949k | $399k | $691k | $269k |
| 0.5 s | $693k | $143k | $348k | $160k |
| 1 s | $597k | $47k | $273k | $106k |
| **2 s** | **$513k** | **-$37k** | **$183k** | **$43k** |
| 5 s | $105k | -$83k | $121k | $16k |
| 10 s | -$33k | -$99k | $89k | $6k |

- **Corrected on 30 December 2026.** The first version of this report assumed that an auctioned price becomes public
  about 2 seconds after it was published, and gave a range of up to $332k for Base at 2 s because that was only
  inferred. The delay has now been read from the price feeds block by block, and that range no longer applies. The
  results at 2 s hardly changed; those at 0.2 to 1 s went up.
- **Checked on Base:** 26 of 26 unsold prices became usable after 30.2 to 31.0 s, and 60 of 60 sold ones in the block of
  their sale. For Arbitrum the same delay is assumed from a shorter live measurement.
- **Second opinion:** the watch-only bot (separate project) tested the same trades against the state of the chain. In four
  crash moments on 3 and 4 December (154 trades) both methods agreed on every auction, and on 95% of the wins and
  losses at 0.5 s and 90% at 2 s.
- These are upper estimates: other bots would react to a new competitor.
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

- Only sales of prices inside liquidations are in the data. In a check of two crash days 12% of sales were missing.
- 19 days stand for the year. The busiest five are counted in full; the rest are estimates.
- Failed attempts are only recognised when they name the borrower or vault in their call data.
- Bids for priority on Arbitrum (Timeboost) that are paid outside the transaction are not visible.
- Income is capped at the liquidation bonus. Profit of market makers who buy the collateral is partly included.
- A bot that lands in a gap is assumed to get the same swap prices as the real winner.
- Aave V4 and protocols not listed above are missing. Ethereum was not tested.
