#!/usr/bin/env python3
"""Compare two portfolios of stocks/ETFs/mutual funds over a lookback period.

Usage:
    op run --env-file=.env -- python compare_portfolios.py -a VOO,BND -b VTI,VXUS -p 1y

The TIINGO_API_TOKEN env var must be set. Use 1Password's op run to inject it:
    Create a .env file with: TIINGO_API_TOKEN=op://Private/Tiingo/API Token
"""

import argparse
import os
import sys
from datetime import datetime, timedelta

import pandas as pd
import requests


TIINGO_BASE = "https://api.tiingo.com"


def get_headers() -> dict:
    token = os.environ.get("TIINGO_API_TOKEN")
    if not token:
        sys.exit(
            "TIINGO_API_TOKEN not set. Run with:\n"
            "  op run --env-file=.env -- python compare_portfolios.py ..."
        )
    return {
        "Content-Type": "application/json",
        "Authorization": f"Token {token}",
    }


def fetch_prices(tickers: list[str], start: str, end: str) -> pd.DataFrame:
    """Fetch adjusted close prices from Tiingo for a list of tickers."""
    headers = get_headers()
    frames = {}

    for ticker in tickers:
        url = f"{TIINGO_BASE}/tiingo/daily/{ticker}/prices"
        params = {"startDate": start, "endDate": end, "format": "json"}
        resp = requests.get(url, headers=headers, params=params)

        if resp.status_code != 200:
            sys.exit(f"Tiingo error for {ticker}: {resp.status_code} {resp.text[:200]}")

        data = resp.json()
        if not data:
            sys.exit(f"No data returned for {ticker}. Check the ticker symbol.")

        df = pd.DataFrame(data)
        df["date"] = pd.to_datetime(df["date"]).dt.tz_localize(None)
        df = df.set_index("date")
        frames[ticker] = df["adjClose"]

    return pd.DataFrame(frames).dropna()


def portfolio_returns(
    prices: pd.DataFrame,
    weights: dict[str, float],
    expense_ratios: dict[str, float] | None = None,
) -> pd.Series:
    """Calculate weighted portfolio daily returns, net of expense ratios."""
    tickers = list(weights.keys())
    missing = [t for t in tickers if t not in prices.columns]
    if missing:
        sys.exit(f"Missing price data for: {missing}")

    daily_returns = prices[tickers].pct_change().dropna()

    # Subtract daily expense ratio drag (annual ER / 252 trading days)
    if expense_ratios:
        for ticker in tickers:
            er = expense_ratios.get(ticker, 0.0)
            daily_returns[ticker] = daily_returns[ticker] - er / 100 / 252

    w = pd.Series(weights)
    w = w / w.sum()
    return (daily_returns * w).sum(axis=1)


def parse_expense_ratios(spec: str | None) -> dict[str, float] | None:
    """Parse 'VOO:0.03,BND:0.03' into {VOO: 0.03, BND: 0.03} (percentages)."""
    if not spec:
        return None
    ratios = {}
    for item in spec.split(","):
        item = item.strip().upper()
        ticker, er = item.split(":", 1)
        ratios[ticker] = float(er)
    return ratios


def weighted_expense_ratio(
    weights: dict[str, float], expense_ratios: dict[str, float] | None
) -> float | None:
    """Calculate the weighted average expense ratio for a portfolio."""
    if not expense_ratios:
        return None
    w = pd.Series(weights)
    w = w / w.sum()
    return sum(w.get(t, 0) * expense_ratios.get(t, 0) for t in w.index)


def portfolio_stats(daily_returns: pd.Series, name: str, start_value: float = 10000) -> dict:
    """Compute summary statistics for a portfolio."""
    cumulative = (1 + daily_returns).cumprod()
    total_return = cumulative.iloc[-1] - 1
    trading_days = len(daily_returns)
    years = trading_days / 252
    ann_return = (1 + total_return) ** (1 / years) - 1 if years > 0 else 0
    ann_vol = daily_returns.std() * (252 ** 0.5)
    sharpe = ann_return / ann_vol if ann_vol > 0 else 0
    max_dd = (cumulative / cumulative.cummax() - 1).min()

    end_value = start_value * cumulative.iloc[-1]

    return {
        "name": name,
        "start_value": start_value,
        "end_value": end_value,
        "total_return": total_return,
        "ann_return": ann_return,
        "ann_volatility": ann_vol,
        "sharpe_ratio": sharpe,
        "max_drawdown": max_dd,
        "cumulative": cumulative * start_value,
    }


def parse_portfolio(spec: str) -> dict[str, float]:
    """Parse 'AAPL,GOOGL,MSFT' (equal weight) or 'AAPL:0.5,GOOGL:0.3,MSFT:0.2'."""
    holdings = {}
    for item in spec.split(","):
        item = item.strip().upper()
        if ":" in item:
            ticker, weight = item.split(":", 1)
            holdings[ticker] = float(weight)
        else:
            holdings[item] = 1.0
    total = sum(holdings.values())
    return {t: w / total for t, w in holdings.items()}


def print_comparison(stats_a: dict, stats_b: dict):
    """Print a side-by-side comparison table."""
    header = f"{'Metric':<22} {'Portfolio A':<16} {'Portfolio B':<16}"
    print("\n" + "=" * 54)
    print(header)
    print("=" * 54)

    rows = [
        ("Starting Value", "start_value", "${:,.0f}"),
        ("Ending Value", "end_value", "${:,.0f}"),
        ("Total Return", "total_return", "{:+.2%}"),
        ("Ann. Return", "ann_return", "{:+.2%}"),
        ("Ann. Volatility", "ann_volatility", "{:.2%}"),
        ("Sharpe Ratio", "sharpe_ratio", "{:.2f}"),
        ("Max Drawdown", "max_drawdown", "{:.2%}"),
        ("Expense Ratio", "expense_ratio", "{:.2f}%"),
    ]
    for label, key, fmt in rows:
        va_val = stats_a.get(key)
        vb_val = stats_b.get(key)
        if va_val is None and vb_val is None:
            continue
        va = fmt.format(va_val) if va_val is not None else "N/A"
        vb = fmt.format(vb_val) if vb_val is not None else "N/A"
        print(f"  {label:<20} {va:<16} {vb:<16}")

    print("=" * 54)


def plot_cumulative(stats_a: dict, stats_b: dict, output_file: str | None):
    """Plot cumulative returns for both portfolios."""
    try:
        import matplotlib.pyplot as plt
    except ImportError:
        print("Install matplotlib for charts: pip install matplotlib")
        return

    fig, ax = plt.subplots(figsize=(10, 5))
    ax.plot(stats_a["cumulative"], label=f'A: {stats_a["name"]}')
    ax.plot(stats_b["cumulative"], label=f'B: {stats_b["name"]}')
    ax.set_title("Cumulative Portfolio Returns")
    ax.set_ylabel(f"Portfolio Value")
    ax.legend()
    ax.grid(True, alpha=0.3)
    fig.tight_layout()

    if output_file:
        fig.savefig(output_file, dpi=150)
        print(f"Chart saved to {output_file}")
    else:
        plt.show()


def main():
    parser = argparse.ArgumentParser(
        description="Compare two portfolios over a lookback period.",
        epilog=(
            "Examples:\n"
            "  op run --env-file=.env -- %(prog)s -a VOO,BND -b VTI,VXUS -p 1y\n"
            "  op run --env-file=.env -- %(prog)s -a 'AAPL:0.6,MSFT:0.4' -b 'GOOGL:0.5,AMZN:0.5' -p 6m\n"
            "  op run --env-file=.env -- %(prog)s -a SPY -b QQQ -p 5y --save chart.png\n"
            "  op run --env-file=.env -- %(prog)s -a VOO,BND -b VTI,VXUS -p 1y "
            "--er-a 'VOO:0.03,BND:0.03' --er-b 'VTI:0.03,VXUS:0.07'\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("-a", "--portfolio-a", required=True,
                        help="Portfolio A: 'TICK1,TICK2' (equal weight) or 'TICK1:0.6,TICK2:0.4'")
    parser.add_argument("-b", "--portfolio-b", required=True,
                        help="Portfolio B: same format as portfolio A")
    parser.add_argument("-p", "--period", default="1y",
                        help="Lookback period: e.g. 6m, 1y, 3y, 5y, 10y, ytd (default: 1y)")
    parser.add_argument("--er-a", metavar="RATIOS",
                        help="Expense ratios for portfolio A: 'VOO:0.03,BND:0.03' (in %%)")
    parser.add_argument("--er-b", metavar="RATIOS",
                        help="Expense ratios for portfolio B: 'VTI:0.03,VXUS:0.07' (in %%)")
    parser.add_argument("--start-value", type=float, default=10000,
                        help="Starting portfolio value in dollars (default: 10000)")
    parser.add_argument("--save", metavar="FILE", help="Save chart to file instead of displaying")
    parser.add_argument("--no-chart", action="store_true", help="Skip chart, print stats only")

    args = parser.parse_args()

    weights_a = parse_portfolio(args.portfolio_a)
    weights_b = parse_portfolio(args.portfolio_b)
    er_a = parse_expense_ratios(args.er_a)
    er_b = parse_expense_ratios(args.er_b)

    end_date = datetime.today()
    period = args.period.lower().strip()
    if period == "ytd":
        start_date = datetime(end_date.year, 1, 1)
    elif period.endswith("m"):
        months = int(period[:-1])
        start_date = end_date - timedelta(days=months * 30)
    elif period.endswith("y"):
        years = int(period[:-1])
        start_date = end_date - timedelta(days=years * 365)
    elif period.endswith("d"):
        days = int(period[:-1])
        start_date = end_date - timedelta(days=days)
    else:
        sys.exit(f"Invalid period '{args.period}'. Use format like 6m, 1y, 5y, 90d, ytd.")

    start_str = start_date.strftime("%Y-%m-%d")
    end_str = end_date.strftime("%Y-%m-%d")

    all_tickers = sorted(set(list(weights_a.keys()) + list(weights_b.keys())))
    print(f"Fetching data for {all_tickers} from {start_str} to {end_str}...")
    prices = fetch_prices(all_tickers, start_str, end_str)

    returns_a = portfolio_returns(prices, weights_a, er_a)
    returns_b = portfolio_returns(prices, weights_b, er_b)

    label_a = ", ".join(f"{t} ({w:.0%})" for t, w in weights_a.items())
    label_b = ", ".join(f"{t} ({w:.0%})" for t, w in weights_b.items())

    stats_a = portfolio_stats(returns_a, label_a, args.start_value)
    stats_b = portfolio_stats(returns_b, label_b, args.start_value)
    stats_a["expense_ratio"] = weighted_expense_ratio(weights_a, er_a)
    stats_b["expense_ratio"] = weighted_expense_ratio(weights_b, er_b)

    print(f"\nPortfolio A: {label_a}")
    print(f"Portfolio B: {label_b}")
    print(f"Period: {start_str} → {end_str}")
    print_comparison(stats_a, stats_b)

    if not args.no_chart:
        plot_cumulative(stats_a, stats_b, args.save)


if __name__ == "__main__":
    main()
