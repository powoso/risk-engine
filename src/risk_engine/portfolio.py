from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from .models import EngineConfig, Position


@dataclass
class PortfolioSummary:
    bankroll: float
    realized_pnl: float
    unrealized_pnl: float
    total_open_exposure: float
    exposure_by_category: dict[str, float]
    exposure_by_horizon: dict[str, float]
    exposure_by_cluster: dict[str, float]


def unrealized_position_pnl(position: Position) -> float:
    mark = position.current_price if position.current_price is not None else position.model_probability
    if mark is None:
        return 0.0
    shares = position.stake / max(position.entry_price, 1e-9)
    if position.side.upper() == "NO":
        entry_no = 1.0 - position.entry_price
        mark_no = 1.0 - float(mark)
        shares = position.stake / max(entry_no, 1e-9)
        return shares * (mark_no - entry_no)
    return shares * (float(mark) - position.entry_price)


def summarize_portfolio(config: EngineConfig, positions: list[Position]) -> PortfolioSummary:
    realized = sum(p.realized_pnl for p in positions if p.status == "settled")
    open_positions = [p for p in positions if p.status == "open"]

    by_category: dict[str, float] = defaultdict(float)
    by_horizon: dict[str, float] = defaultdict(float)
    by_cluster: dict[str, float] = defaultdict(float)

    total_open = 0.0
    unrealized = 0.0

    for p in open_positions:
        total_open += p.stake
        by_category[p.category] += p.stake
        by_horizon[p.time_horizon] += p.stake
        by_cluster[p.correlation_cluster] += p.stake
        unrealized += unrealized_position_pnl(p)

    bankroll = config.bankroll + realized
    return PortfolioSummary(
        bankroll=bankroll,
        realized_pnl=realized,
        unrealized_pnl=unrealized,
        total_open_exposure=total_open,
        exposure_by_category=dict(sorted(by_category.items(), key=lambda kv: kv[1], reverse=True)),
        exposure_by_horizon=dict(sorted(by_horizon.items(), key=lambda kv: kv[1], reverse=True)),
        exposure_by_cluster=dict(sorted(by_cluster.items(), key=lambda kv: kv[1], reverse=True)),
    )
