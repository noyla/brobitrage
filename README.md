# Brobitrage

The Arbitrage finder and execution brother

## Installation

To install the necessary dependencies for Brobitrage, follow these steps:

1. **Clone the repository:**
   
   `git clone https://github.com/noyla/brobitrage.git`

2. **Navigate to the project directory:**
   
   `cd brobitrage`

3. **Install dependencies:**
   
   `npm install`

## Configuration

API keys are read from the environment. Copy `.env.example` to `.env` (gitignored) and fill it in.
Hardhat loads `.env` itself. For the Python scripts run `set -a; source .env; set +a` first.

## Tests

- `npx hardhat test test/Security.js`: access control and flash-loan checks. Runs on a local chain, no RPC key needed.
- `npx hardhat test test/Brobitrage.js`: runs against a mainnet fork, needs `INFURA_MAINNET_URL`.

## Backtest

`data_miner/src/backtest` replays real Ethereum history to check whether Uniswap V2 / Sushiswap V2
arbitrage makes money after swap fees and gas. It uses a public AWS dataset, so it needs no API key.

```
cd data_miner/src/backtest
pip install -r requirements.txt
python fetch.py --start 2026-12-14 --end 2026-12-27 --data-dir ./backtest_data   # ~0.5-1.2 GB download per day, 10-25 MB kept
python backtest.py --data-dir ./backtest_data --out results
python -m unittest test_backtest
```

See [RESULTS.md](data_miner/src/backtest/RESULTS.md) for what it found.

A second backtest covers Base and Arbitrum with Uniswap V2/V3/V4 and similar pools, and also measures
what real arbitrage bots earned. Findings are in [RESULTS_L2.md](data_miner/src/backtest/RESULTS_L2.md).

```
python l2_fetch.py --chain arbitrum --start 2026-12-15 --end 2026-12-21     # Arbitrum: ~1 min and 50 MB kept per day
python l2_backtest.py --chain arbitrum --out arbitrum                       # Base: ~5 min, 550 MB and up to 7 GB of memory per day
python l2_bids.py --chain base --day 2026-12-15                             # optional, after l2_backtest, ~8 min: ETH paid away as bids
python -m unittest test_l2_backtest
```

A third backtest asks whether a flash-loan liquidation bot would pay on Base or Arbitrum, over a year.
Findings are in
[RESULTS_LIQUIDATIONS.md](data_miner/src/backtest/RESULTS_LIQUIDATIONS.md).

```
python liq_scan.py --chain arbitrum --start 2025-12-22 --end 2026-12-21     # counts liquidations on every day of the year
python liq_fetch.py --chain arbitrum --sample                               # downloads 19 sampled days: ~1 min each, Base ~4 min each
python liq_backtest.py --chain arbitrum --out liq_arbitrum
python -m unittest test_liq_backtest
```
