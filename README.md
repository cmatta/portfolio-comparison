# Portfolio Comparison

Compare two portfolios of stocks, ETFs, or mutual funds over a lookback period. Uses the [Tiingo API](https://www.tiingo.com/) for historical price data.

![Example comparison chart](chart.png)

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install pandas requests matplotlib
```

Create a `.env` file with your Tiingo API token (using [1Password CLI](https://developer.1password.com/docs/cli/) references or a plain token):

```
TIINGO_API_TOKEN=op://Private/Tiingo/API Token
```

## Usage

```bash
op run --env-file=.env -- .venv/bin/python compare_portfolios.py \
  -a PORTFOLIO_A -b PORTFOLIO_B -p PERIOD
```

### Portfolio format

- **Equal weight:** `VOO,BND,VTI`
- **Custom weights:** `VOO:0.6,BND:0.4`

### Options

| Flag | Description | Default |
|------|-------------|---------|
| `-a` | Portfolio A tickers and weights | required |
| `-b` | Portfolio B tickers and weights | required |
| `-p` | Lookback period (`6m`, `1y`, `5y`, `10y`, `ytd`, `90d`) | `1y` |
| `--er-a` | Expense ratios for A: `VOO:0.03,BND:0.03` (in %) | none |
| `--er-b` | Expense ratios for B | none |
| `--start-value` | Starting portfolio value in dollars | `10000` |
| `--save FILE` | Save chart to file instead of displaying | none |
| `--no-chart` | Skip chart, print stats only | false |

### Examples

```bash
# Simple 1-year comparison
op run --env-file=.env -- .venv/bin/python compare_portfolios.py \
  -a VOO,BND -b VTI,VXUS -p 1y

# Custom weights with expense ratios and $50k starting value
op run --env-file=.env -- .venv/bin/python compare_portfolios.py \
  -a 'EQWL:0.20,IVV:0.20,QQQ:0.20,IHF:0.05,IYH:0.05,IGV:0.05,IGF:0.05,RSP:0.05,EQL:0.05,AGG:0.10' \
  -b 'VTI:0.7,VXUS:0.2,VBTLX:0.1' \
  -p 15y --start-value 50000 \
  --er-a 'EQWL:0.25,IVV:0.03,QQQ:0.20,IHF:0.38,IYH:0.38,IGV:0.39,IGF:0.39,RSP:0.20,EQL:0.27,AGG:0.03' \
  --er-b 'VTI:0.03,VXUS:0.05,VBTLX:0.05'
```

### Output metrics

| Metric | Description |
|--------|-------------|
| Starting/Ending Value | Dollar value of portfolio |
| Total Return | Cumulative return over the period |
| Ann. Return | Annualized return |
| Ann. Volatility | Annualized standard deviation of daily returns |
| Sharpe Ratio | Risk-adjusted return (annualized return / volatility) |
| Max Drawdown | Largest peak-to-trough decline |
| Expense Ratio | Weighted average expense ratio (if provided) |
