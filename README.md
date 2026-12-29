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
