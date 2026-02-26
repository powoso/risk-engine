# risk-engine

`risk-engine` is a composable Python library + CLI for portfolio-level risk management across prediction market bets.

## Features

- Portfolio risk aggregation by category, time horizon, and correlation cluster
- Hard risk limits (per-bet, per-category, total open exposure)
- Realized and unrealized P&L tracking
- Kelly sizing: full, half, quarter, simultaneous, and dynamic streak-adjusted sizing
- Drawdown protection with automatic risk scaling and cool-down enforcement
- Monte Carlo simulation (10,000+ paths) with histogram output
- SQLite-backed state and JSON/poly-tracker imports
- Web app dashboard with rich visual risk controls and workflows

## Installation

### 1) Clone from GitHub

```bash
git clone https://github.com/<your-username>/risk-engine.git
cd risk-engine
```

### 2) Create virtual environment

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install --upgrade pip
```

### 3) Install project

```bash
python3 -m pip install -e .
```

## Quick Start

```bash
risk-engine import --json examples/positions.sample.json --replace
risk-engine portfolio
risk-engine limits
risk-engine check --new-bet 0.65 --edge 0.08 --size 50 --category politics --time-horizon weekly --cluster us-politics
risk-engine simulate --sims 10000
```

## Launch Web App

```bash
risk-engine-web --host 127.0.0.1 --port 8787
```

Then open: `http://127.0.0.1:8787`

The web dashboard includes:

- Portfolio summary cards and drawdown status
- Exposure visualization by category, horizon, and correlation cluster
- Limits proximity panel
- New-bet risk qualification with Kelly breakdown
- Monte Carlo simulator with histogram preview
- JSON/poly-tracker import panel
- Live configuration editor

## CLI Commands

- `risk-engine check --new-bet 0.65 --edge 0.08 --size 50`
  - Tests a new opportunity against limits + Kelly/drawdown logic.
- `risk-engine portfolio`
  - Prints portfolio risk summary.
- `risk-engine simulate`
  - Runs Monte Carlo on current open positions.
- `risk-engine limits`
  - Shows configured risk limits and utilization.

Additional useful commands:

- `risk-engine import --json path/to/positions.json`
- `risk-engine import --poly-tracker path/to/export.json`
- `risk-engine config --bankroll 15000 --max-bet-pct 0.02 --max-total-open-pct 0.45`

## JSON Import Shape

The importer supports either:

- An array of positions
- An object with `positions` (or `data`) array

Each position may include:

- `market`, `category`, `time_horizon`, `correlation_cluster`
- `stake`, `entry_price`, `current_price`, `model_probability`
- `status` (`open` or `settled`), `realized_pnl`, `opened_at`, `settled_at`

The poly-tracker importer uses the same JSON parser with broader field aliases.

## Library Usage

```python
from risk_engine import RiskEngine
from risk_engine.models import BetCheckRequest

engine = RiskEngine()
engine.import_json("examples/positions.sample.json", replace=True)

check = engine.check_new_bet(
    BetCheckRequest(
        probability=0.65,
        edge=0.08,
        size=50,
        category="politics",
        time_horizon="weekly",
        correlation_cluster="us-politics",
    )
)
print(check)
```

## Storage

Default database path: `~/.risk_engine/risk_engine.db`

Override with CLI `--db`.
