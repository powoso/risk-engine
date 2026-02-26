from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

from .database import RiskDatabase
from .drawdown import compute_drawdown_state, streaks
from .importers import load_positions_from_json, load_positions_from_poly_tracker
from .kelly import decimal_odds_from_price, dynamic_kelly_multiplier, single_kelly_fraction, simultaneous_kelly_fractions
from .models import BetCheckRequest, DrawdownState, EngineConfig, KellyResult, Position
from .portfolio import summarize_portfolio
from .simulation import monte_carlo_open_positions


class RiskEngine:
    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db = RiskDatabase(db_path=db_path)

    def close(self) -> None:
        self.db.close()

    def config(self) -> EngineConfig:
        return self.db.get_config()

    def set_config(self, config: EngineConfig) -> None:
        self.db.set_config(config)

    def update_bankroll(self, bankroll: float) -> EngineConfig:
        cfg = self.db.get_config()
        cfg.bankroll = float(bankroll)
        self.db.set_config(cfg)
        return cfg

    def import_json(self, path: str | Path, replace: bool = False, source: str = "json") -> int:
        positions = load_positions_from_json(path, source=source)
        return self.db.save_positions(positions, replace=replace)

    def import_poly_tracker(self, path: str | Path, replace: bool = False) -> int:
        positions = load_positions_from_poly_tracker(path)
        return self.db.save_positions(positions, replace=replace)

    def positions(self) -> list[Position]:
        return self.db.fetch_positions()

    def portfolio(self) -> dict[str, Any]:
        cfg = self.db.get_config()
        positions = self.db.fetch_positions()
        summary = summarize_portfolio(cfg, positions)
        drawdown_state = compute_drawdown_state(cfg, positions)
        self.db.set_config(cfg)

        return {
            "bankroll": summary.bankroll,
            "realized_pnl": summary.realized_pnl,
            "unrealized_pnl": summary.unrealized_pnl,
            "open_exposure": summary.total_open_exposure,
            "exposure_by_category": summary.exposure_by_category,
            "exposure_by_horizon": summary.exposure_by_horizon,
            "exposure_by_cluster": summary.exposure_by_cluster,
            "drawdown": asdict(drawdown_state),
        }

    def limits_status(self) -> dict[str, Any]:
        cfg = self.db.get_config()
        positions = self.db.fetch_positions()
        summary = summarize_portfolio(cfg, positions)

        open_positions = [p for p in positions if p.status == "open"]
        by_category: dict[str, float] = {}
        for p in open_positions:
            by_category[p.category] = by_category.get(p.category, 0.0) + p.stake

        max_bet_amt = summary.bankroll * cfg.risk_limits.max_bet_pct
        max_cat_amt = summary.bankroll * cfg.risk_limits.max_category_pct
        max_total_amt = summary.bankroll * cfg.risk_limits.max_total_open_pct

        cat_util = {
            cat: {
                "used": stake,
                "limit": max_cat_amt,
                "pct_used": (stake / max_cat_amt if max_cat_amt > 0 else 0.0),
            }
            for cat, stake in sorted(by_category.items(), key=lambda kv: kv[1], reverse=True)
        }

        return {
            "max_bet_amount": max_bet_amt,
            "max_category_amount": max_cat_amt,
            "max_total_open_amount": max_total_amt,
            "open_exposure": summary.total_open_exposure,
            "open_exposure_utilization": (
                summary.total_open_exposure / max_total_amt if max_total_amt > 0 else 0.0
            ),
            "category_utilization": cat_util,
            "risk_limits": asdict(cfg.risk_limits),
        }

    def _odds_from_request(self, request: BetCheckRequest) -> tuple[float, float]:
        if request.odds is not None:
            odds = max(float(request.odds), 1.01)
            implied_price = 1.0 / odds
            return odds, implied_price
        if request.edge is not None:
            market_price = max(min(request.probability - request.edge, 0.999), 0.001)
            return decimal_odds_from_price(market_price), market_price
        return 2.0, 0.5

    def _kelly_for_bet(
        self,
        request: BetCheckRequest,
        cfg: EngineConfig,
        positions: list[Position],
        drawdown_state: DrawdownState,
    ) -> KellyResult:
        odds, implied_price = self._odds_from_request(request)
        single = single_kelly_fraction(request.probability, odds)

        open_positions = [p for p in positions if p.status == "open"]
        candidate = Position(
            market="candidate",
            category=request.category,
            time_horizon=request.time_horizon,
            correlation_cluster=request.correlation_cluster,
            stake=max(request.size, 1.0),
            entry_price=implied_price,
            model_probability=request.probability,
            source="check",
            status="open",
            opened_at=datetime.utcnow().isoformat(timespec="seconds"),
        )

        sim_fractions = simultaneous_kelly_fractions(
            open_positions + [candidate],
            config=cfg.kelly,
            max_total_fraction=cfg.risk_limits.max_total_open_pct,
        )
        simultaneous = float(sim_fractions[-1]) if sim_fractions.size else 0.0

        settled = [p for p in positions if p.status == "settled"]
        loss_streak, win_streak = streaks(settled)
        dynamic_mult = dynamic_kelly_multiplier(loss_streak, win_streak, cfg.kelly)
        dynamic_mult *= drawdown_state.drawdown_reduction_multiplier

        if drawdown_state.cooldown_active or drawdown_state.daily_loss <= -drawdown_state.daily_loss_limit:
            dynamic_mult = 0.0

        return KellyResult(
            full_fraction=single.full,
            half_fraction=single.half,
            quarter_fraction=single.quarter,
            simultaneous_fraction=simultaneous,
            dynamic_multiplier=dynamic_mult,
        )

    def check_new_bet(self, request: BetCheckRequest) -> dict[str, Any]:
        cfg = self.db.get_config()
        positions = self.db.fetch_positions()
        summary = summarize_portfolio(cfg, positions)
        drawdown_state = compute_drawdown_state(cfg, positions)
        self.db.set_config(cfg)

        limits = cfg.risk_limits
        max_bet_amt = summary.bankroll * limits.max_bet_pct
        max_cat_amt = summary.bankroll * limits.max_category_pct
        max_total_amt = summary.bankroll * limits.max_total_open_pct

        open_positions = [p for p in positions if p.status == "open"]
        cat_exposure = sum(p.stake for p in open_positions if p.category == request.category)

        category_remaining = max(0.0, max_cat_amt - cat_exposure)
        total_remaining = max(0.0, max_total_amt - summary.total_open_exposure)
        hard_cap = max(0.0, min(max_bet_amt, category_remaining, total_remaining))

        kelly = self._kelly_for_bet(request, cfg, positions, drawdown_state)

        full_size = summary.bankroll * kelly.full_fraction
        half_size = summary.bankroll * kelly.half_fraction
        quarter_size = summary.bankroll * kelly.quarter_fraction
        simultaneous_size = summary.bankroll * kelly.simultaneous_fraction
        dynamic_size = half_size * kelly.dynamic_multiplier

        if simultaneous_size > 0:
            recommended_size = min(dynamic_size, simultaneous_size, hard_cap)
        else:
            recommended_size = min(dynamic_size, hard_cap)

        violations: list[str] = []
        warnings: list[str] = []

        if request.size > max_bet_amt:
            violations.append("Proposed stake exceeds max bankroll-per-bet limit")
        if request.size > category_remaining:
            violations.append("Proposed stake exceeds remaining category limit")
        if request.size > total_remaining:
            violations.append("Proposed stake exceeds remaining total open exposure limit")
        if drawdown_state.daily_loss <= -drawdown_state.daily_loss_limit:
            violations.append("Daily loss limit breached; new bets are blocked")
        if drawdown_state.cooldown_active:
            violations.append("Cool-down period active; new bets are blocked")

        if request.size > recommended_size and recommended_size > 0:
            warnings.append("Proposed stake exceeds Kelly/drawdown adjusted recommendation")

        approved = len(violations) == 0

        return {
            "approved": approved,
            "violations": violations,
            "warnings": warnings,
            "recommended_size": max(0.0, recommended_size),
            "proposed_size": request.size,
            "hard_cap": hard_cap,
            "limits": {
                "max_bet_amount": max_bet_amt,
                "category_remaining": category_remaining,
                "total_remaining": total_remaining,
            },
            "kelly": {
                "full_fraction": kelly.full_fraction,
                "half_fraction": kelly.half_fraction,
                "quarter_fraction": kelly.quarter_fraction,
                "simultaneous_fraction": kelly.simultaneous_fraction,
                "dynamic_multiplier": kelly.dynamic_multiplier,
                "full_size": full_size,
                "half_size": half_size,
                "quarter_size": quarter_size,
                "simultaneous_size": simultaneous_size,
                "dynamic_size": dynamic_size,
            },
            "drawdown": asdict(drawdown_state),
        }

    def simulate(self, n_sims: int = 10000, histogram_path: str | Path = "reports/monte_carlo_hist.png") -> dict[str, Any]:
        cfg = self.db.get_config()
        positions = self.db.fetch_positions()
        summary = summarize_portfolio(cfg, positions)
        sim = monte_carlo_open_positions(
            positions=positions,
            bankroll=summary.bankroll,
            kelly_config=cfg.kelly,
            n_sims=n_sims,
            histogram_path=histogram_path,
        )
        return asdict(sim)

    def dashboard(self) -> dict[str, Any]:
        return {
            "portfolio": self.portfolio(),
            "limits": self.limits_status(),
            "config": self.config().to_dict(),
            "position_count": len(self.positions()),
        }
