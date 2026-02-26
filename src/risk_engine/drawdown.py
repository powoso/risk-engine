from __future__ import annotations

from datetime import datetime, timedelta

from .models import DrawdownState, EngineConfig, Position


def streaks(settled: list[Position]) -> tuple[int, int]:
    ordered = sorted(
        [p for p in settled if p.status == "settled"],
        key=lambda p: (p.settled_at or p.opened_at or ""),
        reverse=True,
    )
    loss_streak = 0
    win_streak = 0
    if not ordered:
        return 0, 0

    first_is_win = ordered[0].realized_pnl > 0
    for p in ordered:
        if first_is_win and p.realized_pnl > 0:
            win_streak += 1
        elif (not first_is_win) and p.realized_pnl <= 0:
            loss_streak += 1
        else:
            break
    return loss_streak, win_streak


def compute_drawdown_state(config: EngineConfig, positions: list[Position], now: datetime | None = None) -> DrawdownState:
    now = now or datetime.utcnow()
    settled = [p for p in positions if p.status == "settled"]
    ordered = sorted(settled, key=lambda p: (p.settled_at or p.opened_at or ""))

    equity = config.bankroll
    peak = equity
    max_drawdown = 0.0

    for p in ordered:
        equity += p.realized_pnl
        if equity > peak:
            peak = equity
        drawdown = (peak - equity) / peak if peak > 0 else 1.0
        max_drawdown = max(max_drawdown, drawdown)

    current_drawdown = (peak - equity) / peak if peak > 0 else 1.0

    draw_cfg = config.drawdown
    reduction_multiplier = 1.0
    if current_drawdown >= draw_cfg.max_drawdown_pct:
        reduction_multiplier = max(0.0, 1.0 - draw_cfg.drawdown_reduction_pct)

    today = now.date().isoformat()
    daily_loss = sum(
        p.realized_pnl
        for p in settled
        if (p.settled_at or "").startswith(today)
    )

    daily_limit = (config.bankroll + sum(p.realized_pnl for p in settled)) * draw_cfg.daily_loss_limit_pct
    cooldown_active = config.cooldown_active(now)

    if daily_loss <= -daily_limit and not cooldown_active:
        config.cooldown_until = (now + timedelta(hours=draw_cfg.cooldown_hours)).isoformat(timespec="seconds")
        cooldown_active = True

    return DrawdownState(
        current_drawdown_pct=current_drawdown,
        max_drawdown_pct=max_drawdown,
        drawdown_reduction_multiplier=reduction_multiplier,
        daily_loss=daily_loss,
        daily_loss_limit=daily_limit,
        cooldown_active=cooldown_active,
        cooldown_until=config.cooldown_until,
    )
