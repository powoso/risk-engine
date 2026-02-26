from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class RiskLimits:
    max_bet_pct: float = 0.03
    max_category_pct: float = 0.20
    max_total_open_pct: float = 0.50


@dataclass
class DrawdownConfig:
    max_drawdown_pct: float = 0.12
    drawdown_reduction_pct: float = 0.30
    daily_loss_limit_pct: float = 0.04
    cooldown_hours: int = 24


@dataclass
class KellyConfig:
    losing_streak_step: float = 0.10
    winning_streak_step: float = 0.05
    min_multiplier: float = 0.25
    max_multiplier: float = 1.25
    same_cluster_corr: float = 0.40
    cross_cluster_corr: float = 0.05


@dataclass
class EngineConfig:
    bankroll: float = 10000.0
    risk_limits: RiskLimits = field(default_factory=RiskLimits)
    drawdown: DrawdownConfig = field(default_factory=DrawdownConfig)
    kelly: KellyConfig = field(default_factory=KellyConfig)
    cooldown_until: str | None = None

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        return payload

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "EngineConfig":
        risk_payload = payload.get("risk_limits", {})
        drawdown_payload = payload.get("drawdown", {})
        kelly_payload = payload.get("kelly", {})
        return cls(
            bankroll=float(payload.get("bankroll", 10000.0)),
            risk_limits=RiskLimits(
                max_bet_pct=float(risk_payload.get("max_bet_pct", 0.03)),
                max_category_pct=float(risk_payload.get("max_category_pct", 0.20)),
                max_total_open_pct=float(risk_payload.get("max_total_open_pct", 0.50)),
            ),
            drawdown=DrawdownConfig(
                max_drawdown_pct=float(drawdown_payload.get("max_drawdown_pct", 0.12)),
                drawdown_reduction_pct=float(drawdown_payload.get("drawdown_reduction_pct", 0.30)),
                daily_loss_limit_pct=float(drawdown_payload.get("daily_loss_limit_pct", 0.04)),
                cooldown_hours=int(drawdown_payload.get("cooldown_hours", 24)),
            ),
            kelly=KellyConfig(
                losing_streak_step=float(kelly_payload.get("losing_streak_step", 0.10)),
                winning_streak_step=float(kelly_payload.get("winning_streak_step", 0.05)),
                min_multiplier=float(kelly_payload.get("min_multiplier", 0.25)),
                max_multiplier=float(kelly_payload.get("max_multiplier", 1.25)),
                same_cluster_corr=float(kelly_payload.get("same_cluster_corr", 0.40)),
                cross_cluster_corr=float(kelly_payload.get("cross_cluster_corr", 0.05)),
            ),
            cooldown_until=payload.get("cooldown_until"),
        )

    def cooldown_active(self, now: datetime) -> bool:
        if not self.cooldown_until:
            return False
        return now < datetime.fromisoformat(self.cooldown_until)


@dataclass
class Position:
    market: str
    category: str
    time_horizon: str
    correlation_cluster: str
    stake: float
    entry_price: float
    current_price: float | None = None
    model_probability: float | None = None
    side: str = "YES"
    status: str = "open"
    opened_at: str | None = None
    settled_at: str | None = None
    realized_pnl: float = 0.0
    source: str = "json"
    external_id: str | None = None

    @classmethod
    def from_row(cls, row: Any) -> "Position":
        return cls(
            market=row["market"],
            category=row["category"],
            time_horizon=row["time_horizon"],
            correlation_cluster=row["correlation_cluster"],
            stake=float(row["stake"]),
            entry_price=float(row["entry_price"]),
            current_price=(float(row["current_price"]) if row["current_price"] is not None else None),
            model_probability=(
                float(row["model_probability"]) if row["model_probability"] is not None else None
            ),
            side=row["side"],
            status=row["status"],
            opened_at=row["opened_at"],
            settled_at=row["settled_at"],
            realized_pnl=float(row["realized_pnl"] or 0.0),
            source=row["source"],
            external_id=row["external_id"],
        )


@dataclass
class BetCheckRequest:
    probability: float
    edge: float | None
    size: float
    category: str
    time_horizon: str
    correlation_cluster: str
    odds: float | None = None


@dataclass
class KellyResult:
    full_fraction: float
    half_fraction: float
    quarter_fraction: float
    simultaneous_fraction: float
    dynamic_multiplier: float


@dataclass
class DrawdownState:
    current_drawdown_pct: float
    max_drawdown_pct: float
    drawdown_reduction_multiplier: float
    daily_loss: float
    daily_loss_limit: float
    cooldown_active: bool
    cooldown_until: str | None


@dataclass
class SimulationSummary:
    expected_pnl: float
    probability_of_ruin: float
    percentile_5: float
    percentile_50: float
    percentile_95: float
    samples: int
    histogram_path: str
