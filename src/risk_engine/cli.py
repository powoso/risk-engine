from __future__ import annotations

import argparse
import json
from pathlib import Path

from rich.console import Console
from rich.table import Table

from .engine import RiskEngine
from .models import BetCheckRequest


console = Console()


def _add_db_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--db",
        default=str(Path.home() / ".risk_engine" / "risk_engine.db"),
        help="SQLite database path (default: ~/.risk_engine/risk_engine.db)",
    )


def _print_exposure_table(title: str, data: dict[str, float], bankroll: float) -> None:
    table = Table(title=title)
    table.add_column("Bucket")
    table.add_column("Exposure", justify="right")
    table.add_column("% Bankroll", justify="right")

    for key, value in data.items():
        pct = (value / bankroll * 100.0) if bankroll else 0.0
        table.add_row(str(key), f"${value:,.2f}", f"{pct:.2f}%")
    if not data:
        table.add_row("-", "$0.00", "0.00%")
    console.print(table)


def cmd_import(args: argparse.Namespace) -> int:
    engine = RiskEngine(db_path=args.db)
    try:
        if args.json:
            count = engine.import_json(args.json, replace=args.replace, source="json")
        elif args.poly_tracker:
            count = engine.import_poly_tracker(args.poly_tracker, replace=args.replace)
        else:
            raise ValueError("Provide --json or --poly-tracker")
    finally:
        engine.close()

    console.print(f"Imported {count} positions")
    return 0


def cmd_config(args: argparse.Namespace) -> int:
    engine = RiskEngine(db_path=args.db)
    try:
        cfg = engine.config()
        changed = False

        if args.bankroll is not None:
            cfg.bankroll = float(args.bankroll)
            changed = True
        if args.max_bet_pct is not None:
            cfg.risk_limits.max_bet_pct = float(args.max_bet_pct)
            changed = True
        if args.max_category_pct is not None:
            cfg.risk_limits.max_category_pct = float(args.max_category_pct)
            changed = True
        if args.max_total_open_pct is not None:
            cfg.risk_limits.max_total_open_pct = float(args.max_total_open_pct)
            changed = True
        if args.max_drawdown_pct is not None:
            cfg.drawdown.max_drawdown_pct = float(args.max_drawdown_pct)
            changed = True
        if args.drawdown_reduction_pct is not None:
            cfg.drawdown.drawdown_reduction_pct = float(args.drawdown_reduction_pct)
            changed = True
        if args.daily_loss_limit_pct is not None:
            cfg.drawdown.daily_loss_limit_pct = float(args.daily_loss_limit_pct)
            changed = True
        if args.cooldown_hours is not None:
            cfg.drawdown.cooldown_hours = int(args.cooldown_hours)
            changed = True
        if args.losing_streak_step is not None:
            cfg.kelly.losing_streak_step = float(args.losing_streak_step)
            changed = True
        if args.winning_streak_step is not None:
            cfg.kelly.winning_streak_step = float(args.winning_streak_step)
            changed = True

        if changed:
            engine.db.set_config(cfg)

        console.print_json(json.dumps(cfg.to_dict(), indent=2))
    finally:
        engine.close()
    return 0


def cmd_portfolio(args: argparse.Namespace) -> int:
    engine = RiskEngine(db_path=args.db)
    try:
        result = engine.portfolio()
    finally:
        engine.close()

    summary = Table(title="Portfolio Risk Summary")
    summary.add_column("Metric")
    summary.add_column("Value", justify="right")
    summary.add_row("Bankroll", f"${result['bankroll']:,.2f}")
    summary.add_row("Realized P&L", f"${result['realized_pnl']:,.2f}")
    summary.add_row("Unrealized P&L", f"${result['unrealized_pnl']:,.2f}")
    summary.add_row("Open Exposure", f"${result['open_exposure']:,.2f}")

    dd = result["drawdown"]
    summary.add_row("Current Drawdown", f"{dd['current_drawdown_pct'] * 100:.2f}%")
    summary.add_row("Max Drawdown", f"{dd['max_drawdown_pct'] * 100:.2f}%")
    summary.add_row("Daily Loss", f"${dd['daily_loss']:,.2f}")
    summary.add_row("Daily Loss Limit", f"${dd['daily_loss_limit']:,.2f}")
    summary.add_row("Cool-down Active", "YES" if dd["cooldown_active"] else "NO")

    console.print(summary)
    _print_exposure_table("Exposure by Category", result["exposure_by_category"], result["bankroll"])
    _print_exposure_table("Exposure by Time Horizon", result["exposure_by_horizon"], result["bankroll"])
    _print_exposure_table("Exposure by Correlation Cluster", result["exposure_by_cluster"], result["bankroll"])
    return 0


def cmd_limits(args: argparse.Namespace) -> int:
    engine = RiskEngine(db_path=args.db)
    try:
        status = engine.limits_status()
    finally:
        engine.close()

    table = Table(title="Risk Limits")
    table.add_column("Limit")
    table.add_column("Value", justify="right")
    table.add_column("Current", justify="right")
    table.add_column("Utilization", justify="right")

    table.add_row(
        "Max per bet",
        f"${status['max_bet_amount']:,.2f}",
        "N/A",
        "N/A",
    )
    table.add_row(
        "Max total open",
        f"${status['max_total_open_amount']:,.2f}",
        f"${status['open_exposure']:,.2f}",
        f"{status['open_exposure_utilization'] * 100:.2f}%",
    )
    table.add_row(
        "Max per category",
        f"${status['max_category_amount']:,.2f}",
        "See below",
        "See below",
    )
    console.print(table)

    cat_table = Table(title="Category Utilization")
    cat_table.add_column("Category")
    cat_table.add_column("Used", justify="right")
    cat_table.add_column("Limit", justify="right")
    cat_table.add_column("Utilization", justify="right")
    for category, row in status["category_utilization"].items():
        cat_table.add_row(
            category,
            f"${row['used']:,.2f}",
            f"${row['limit']:,.2f}",
            f"{row['pct_used'] * 100:.2f}%",
        )
    if not status["category_utilization"]:
        cat_table.add_row("-", "$0.00", f"${status['max_category_amount']:,.2f}", "0.00%")
    console.print(cat_table)
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    if args.edge is None and args.odds is None:
        raise ValueError("Provide --edge or --odds")

    engine = RiskEngine(db_path=args.db)
    try:
        payload = BetCheckRequest(
            probability=float(args.new_bet),
            edge=(float(args.edge) if args.edge is not None else None),
            size=float(args.size),
            category=args.category,
            time_horizon=args.time_horizon,
            correlation_cluster=args.cluster,
            odds=(float(args.odds) if args.odds is not None else None),
        )
        result = engine.check_new_bet(payload)
    finally:
        engine.close()

    verdict = "APPROVED" if result["approved"] else "REJECTED"
    console.print(f"[bold]{verdict}[/bold]")

    top = Table(title="New Bet Risk Check")
    top.add_column("Metric")
    top.add_column("Value", justify="right")
    top.add_row("Proposed Size", f"${result['proposed_size']:,.2f}")
    top.add_row("Recommended Size", f"${result['recommended_size']:,.2f}")
    top.add_row("Hard Cap", f"${result['hard_cap']:,.2f}")
    top.add_row("Per-Bet Limit", f"${result['limits']['max_bet_amount']:,.2f}")
    top.add_row("Category Remaining", f"${result['limits']['category_remaining']:,.2f}")
    top.add_row("Total Exposure Remaining", f"${result['limits']['total_remaining']:,.2f}")
    console.print(top)

    kelly = result["kelly"]
    kt = Table(title="Kelly Sizing")
    kt.add_column("Variant")
    kt.add_column("Fraction", justify="right")
    kt.add_column("Size", justify="right")
    kt.add_row("Full Kelly", f"{kelly['full_fraction'] * 100:.2f}%", f"${kelly['full_size']:,.2f}")
    kt.add_row("Half Kelly", f"{kelly['half_fraction'] * 100:.2f}%", f"${kelly['half_size']:,.2f}")
    kt.add_row("Quarter Kelly", f"{kelly['quarter_fraction'] * 100:.2f}%", f"${kelly['quarter_size']:,.2f}")
    kt.add_row(
        "Simultaneous Kelly",
        f"{kelly['simultaneous_fraction'] * 100:.2f}%",
        f"${kelly['simultaneous_size']:,.2f}",
    )
    kt.add_row("Dynamic Multiplier", f"x{kelly['dynamic_multiplier']:.3f}", f"${kelly['dynamic_size']:,.2f}")
    console.print(kt)

    if result["violations"]:
        console.print("[bold red]Violations:[/bold red]")
        for item in result["violations"]:
            console.print(f"- {item}")

    if result["warnings"]:
        console.print("[bold yellow]Warnings:[/bold yellow]")
        for item in result["warnings"]:
            console.print(f"- {item}")

    return 0 if result["approved"] else 2


def cmd_simulate(args: argparse.Namespace) -> int:
    engine = RiskEngine(db_path=args.db)
    try:
        sim = engine.simulate(n_sims=args.sims, histogram_path=args.histogram)
    finally:
        engine.close()

    table = Table(title="Monte Carlo Simulation")
    table.add_column("Metric")
    table.add_column("Value", justify="right")
    table.add_row("Samples", str(sim["samples"]))
    table.add_row("Expected P&L", f"${sim['expected_pnl']:,.2f}")
    table.add_row("Probability of Ruin", f"{sim['probability_of_ruin'] * 100:.2f}%")
    table.add_row("5th Percentile", f"${sim['percentile_5']:,.2f}")
    table.add_row("Median", f"${sim['percentile_50']:,.2f}")
    table.add_row("95th Percentile", f"${sim['percentile_95']:,.2f}")
    table.add_row("Histogram", sim["histogram_path"])
    console.print(table)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="risk-engine", description="Prediction market portfolio risk engine")
    subparsers = parser.add_subparsers(dest="command", required=True)

    p_portfolio = subparsers.add_parser("portfolio", help="Show current portfolio risk summary")
    _add_db_argument(p_portfolio)
    p_portfolio.set_defaults(func=cmd_portfolio)

    p_limits = subparsers.add_parser("limits", help="Show current risk limits and utilization")
    _add_db_argument(p_limits)
    p_limits.set_defaults(func=cmd_limits)

    p_check = subparsers.add_parser("check", help="Check whether a new bet fits risk limits")
    _add_db_argument(p_check)
    p_check.add_argument("--new-bet", required=True, type=float, help="Model win probability for the new bet")
    p_check.add_argument("--edge", type=float, help="Model edge vs market probability")
    p_check.add_argument("--odds", type=float, help="Decimal odds for the candidate bet")
    p_check.add_argument("--size", required=True, type=float, help="Proposed stake in dollars")
    p_check.add_argument("--category", default="uncategorized")
    p_check.add_argument("--time-horizon", default="unspecified")
    p_check.add_argument("--cluster", default="uncategorized")
    p_check.set_defaults(func=cmd_check)

    p_sim = subparsers.add_parser("simulate", help="Run Monte Carlo simulation on open positions")
    _add_db_argument(p_sim)
    p_sim.add_argument("--sims", default=10000, type=int)
    p_sim.add_argument("--histogram", default="reports/monte_carlo_hist.png")
    p_sim.set_defaults(func=cmd_simulate)

    p_import = subparsers.add_parser("import", help="Import positions from JSON or poly-tracker export")
    _add_db_argument(p_import)
    p_import.add_argument("--json", help="Path to JSON positions file")
    p_import.add_argument("--poly-tracker", help="Path to poly-tracker JSON export")
    p_import.add_argument("--replace", action="store_true", help="Replace existing positions before import")
    p_import.set_defaults(func=cmd_import)

    p_config = subparsers.add_parser("config", help="View or set risk engine configuration")
    _add_db_argument(p_config)
    p_config.add_argument("--bankroll", type=float)
    p_config.add_argument("--max-bet-pct", type=float)
    p_config.add_argument("--max-category-pct", type=float)
    p_config.add_argument("--max-total-open-pct", type=float)
    p_config.add_argument("--max-drawdown-pct", type=float)
    p_config.add_argument("--drawdown-reduction-pct", type=float)
    p_config.add_argument("--daily-loss-limit-pct", type=float)
    p_config.add_argument("--cooldown-hours", type=int)
    p_config.add_argument("--losing-streak-step", type=float)
    p_config.add_argument("--winning-streak-step", type=float)
    p_config.set_defaults(func=cmd_config)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
