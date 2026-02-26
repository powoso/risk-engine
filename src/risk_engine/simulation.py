from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
from scipy.stats import norm

from .models import KellyConfig, Position, SimulationSummary


def _cluster_corr(a: Position, b: Position, config: KellyConfig) -> float:
    if a.correlation_cluster == b.correlation_cluster:
        return config.same_cluster_corr
    return config.cross_cluster_corr


def _position_win_probability(position: Position) -> float:
    p = position.model_probability
    if p is None:
        p = position.current_price if position.current_price is not None else position.entry_price
    return max(0.001, min(float(p), 0.999))


def _position_pnl_outcomes(position: Position) -> tuple[float, float]:
    if position.side.upper() == "NO":
        buy_price = 1.0 - position.entry_price
        b = (1.0 - buy_price) / max(buy_price, 1e-9)
    else:
        b = (1.0 - position.entry_price) / max(position.entry_price, 1e-9)
    win_pnl = position.stake * b
    lose_pnl = -position.stake
    return win_pnl, lose_pnl


def monte_carlo_open_positions(
    positions: list[Position],
    bankroll: float,
    kelly_config: KellyConfig,
    n_sims: int = 10000,
    histogram_path: str | Path = "reports/monte_carlo_hist.png",
) -> SimulationSummary:
    open_positions = [p for p in positions if p.status == "open"]
    if not open_positions:
        path = Path(histogram_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        plt.figure(figsize=(8, 5))
        plt.hist([0.0], bins=1)
        plt.title("No open positions")
        plt.savefig(path, dpi=130, bbox_inches="tight")
        plt.close()
        return SimulationSummary(
            expected_pnl=0.0,
            probability_of_ruin=0.0,
            percentile_5=0.0,
            percentile_50=0.0,
            percentile_95=0.0,
            samples=n_sims,
            histogram_path=str(path),
        )

    n = len(open_positions)
    means = np.zeros(n)
    corr = np.eye(n)

    for i, position in enumerate(open_positions):
        means[i] = _position_win_probability(position)

    for i in range(n):
        for j in range(i + 1, n):
            c = _cluster_corr(open_positions[i], open_positions[j], kelly_config)
            corr[i, j] = c
            corr[j, i] = c

    eigvals, eigvecs = np.linalg.eigh(corr)
    eigvals = np.clip(eigvals, 1e-6, None)
    corr_psd = eigvecs @ np.diag(eigvals) @ eigvecs.T

    chol = np.linalg.cholesky(corr_psd)
    z = np.random.normal(size=(n_sims, n))
    correlated = z @ chol.T
    uniforms = norm.cdf(correlated)

    outcomes = np.zeros((n_sims, n), dtype=float)
    for i, p in enumerate(open_positions):
        win_pnl, lose_pnl = _position_pnl_outcomes(p)
        outcomes[:, i] = np.where(uniforms[:, i] < means[i], win_pnl, lose_pnl)

    total_pnl = outcomes.sum(axis=1)
    final_equity = bankroll + total_pnl

    expected = float(np.mean(total_pnl))
    ruin = float(np.mean(final_equity <= 0.0))
    p5, p50, p95 = np.percentile(total_pnl, [5, 50, 95]).tolist()

    path = Path(histogram_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    plt.figure(figsize=(10, 6))
    plt.hist(total_pnl, bins=60, color="#2f6d9f", alpha=0.85)
    plt.axvline(expected, color="#f26419", linestyle="--", linewidth=2, label=f"Expected P&L: {expected:.2f}")
    plt.title("Monte Carlo Portfolio P&L Distribution")
    plt.xlabel("Final Open-Position P&L")
    plt.ylabel("Frequency")
    plt.legend()
    plt.grid(alpha=0.25)
    plt.savefig(path, dpi=130, bbox_inches="tight")
    plt.close()

    return SimulationSummary(
        expected_pnl=expected,
        probability_of_ruin=ruin,
        percentile_5=float(p5),
        percentile_50=float(p50),
        percentile_95=float(p95),
        samples=n_sims,
        histogram_path=str(path),
    )
