from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .models import KellyConfig, Position


EPS = 1e-9


@dataclass
class SingleKelly:
    full: float
    half: float
    quarter: float


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(value, high))


def decimal_odds_from_price(price: float) -> float:
    safe_price = clamp(price, 0.001, 0.999)
    return 1.0 / safe_price


def single_kelly_fraction(probability: float, decimal_odds: float) -> SingleKelly:
    p = clamp(probability, 0.001, 0.999)
    b = max(decimal_odds - 1.0, EPS)
    q = 1.0 - p
    full = (b * p - q) / b
    full = max(0.0, full)
    return SingleKelly(full=full, half=full * 0.5, quarter=full * 0.25)


def dynamic_kelly_multiplier(loss_streak: int, win_streak: int, config: KellyConfig) -> float:
    raw = 1.0 + (win_streak * config.winning_streak_step) - (loss_streak * config.losing_streak_step)
    return clamp(raw, config.min_multiplier, config.max_multiplier)


def _position_mu_var(position: Position) -> tuple[float, float]:
    p = position.model_probability
    if p is None:
        p = position.current_price if position.current_price is not None else position.entry_price
    p = clamp(float(p), 0.001, 0.999)
    b = (1.0 - position.entry_price) / max(position.entry_price, EPS)
    mu = p * b - (1.0 - p)
    var = p * ((b - mu) ** 2) + (1.0 - p) * ((-1.0 - mu) ** 2)
    return mu, max(var, EPS)


def simultaneous_kelly_fractions(positions: list[Position], config: KellyConfig, max_total_fraction: float) -> np.ndarray:
    if not positions:
        return np.zeros(0)

    n = len(positions)
    mu = np.zeros(n)
    var = np.zeros(n)
    corr = np.eye(n)

    for i, position in enumerate(positions):
        mu[i], var[i] = _position_mu_var(position)

    for i in range(n):
        for j in range(i + 1, n):
            same_cluster = positions[i].correlation_cluster == positions[j].correlation_cluster
            corr_ij = config.same_cluster_corr if same_cluster else config.cross_cluster_corr
            corr[i, j] = corr_ij
            corr[j, i] = corr_ij

    std = np.sqrt(var)
    sigma = np.outer(std, std) * corr
    sigma += np.eye(n) * 1e-6

    eigvals, eigvecs = np.linalg.eigh(sigma)
    eigvals = np.clip(eigvals, 1e-6, None)
    sigma_psd = eigvecs @ np.diag(eigvals) @ eigvecs.T

    inv_sigma = np.linalg.pinv(sigma_psd)
    raw_f = inv_sigma @ mu
    raw_f = np.clip(raw_f, 0.0, 1.0)

    total = float(np.sum(raw_f))
    if total > max_total_fraction and total > 0:
        raw_f *= max_total_fraction / total

    return raw_f
