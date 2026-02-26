from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from .models import Position


def _first(payload: dict[str, Any], names: list[str], default: Any = None) -> Any:
    for name in names:
        if name in payload and payload[name] is not None:
            return payload[name]
    return default


def _norm_status(value: str | None) -> str:
    if not value:
        return "open"
    text = str(value).lower()
    if text in {"settled", "closed", "done", "resolved"}:
        return "settled"
    return "open"


def _parse_row(row: dict[str, Any], source: str) -> Position:
    market = str(_first(row, ["market", "title", "name", "event", "contract"], "unknown-market"))
    category = str(_first(row, ["category", "sector", "tag"], "uncategorized"))
    horizon = str(_first(row, ["time_horizon", "horizon", "timeframe", "expiry_bucket"], "unknown"))
    cluster = str(_first(row, ["correlation_cluster", "cluster", "corr_cluster"], category))
    stake = float(_first(row, ["stake", "size", "position_size", "notional"], 0.0))
    entry_price = float(_first(row, ["entry_price", "price", "avg_price", "cost"], 0.5))
    current_price = _first(row, ["current_price", "mark_price", "mid_price"], None)
    model_probability = _first(row, ["model_probability", "probability", "win_probability", "p"], None)
    side = str(_first(row, ["side", "direction"], "YES")).upper()
    status = _norm_status(_first(row, ["status", "state"], "open"))
    realized_pnl = float(_first(row, ["realized_pnl", "pnl_realized", "closed_pnl"], 0.0))
    opened_at = _first(row, ["opened_at", "created_at", "timestamp"], None)
    settled_at = _first(row, ["settled_at", "closed_at", "resolved_at"], None)

    if opened_at is None:
        opened_at = datetime.utcnow().isoformat(timespec="seconds")

    return Position(
        external_id=str(_first(row, ["id", "position_id", "external_id"], market)),
        source=source,
        market=market,
        category=category,
        time_horizon=horizon,
        correlation_cluster=cluster,
        stake=stake,
        entry_price=max(min(entry_price, 0.999), 0.001),
        current_price=(float(current_price) if current_price is not None else None),
        model_probability=(float(model_probability) if model_probability is not None else None),
        side=side,
        status=status,
        opened_at=str(opened_at),
        settled_at=(str(settled_at) if settled_at is not None else None),
        realized_pnl=realized_pnl,
    )


def load_positions_from_json(path: str | Path, source: str = "json") -> list[Position]:
    payload = json.loads(Path(path).read_text())
    if isinstance(payload, dict):
        rows = payload.get("positions") or payload.get("data") or []
    elif isinstance(payload, list):
        rows = payload
    else:
        raise ValueError("JSON must be an array of positions or an object with a positions field")

    positions: list[Position] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        positions.append(_parse_row(row, source=source))
    return positions


def load_positions_from_poly_tracker(path: str | Path) -> list[Position]:
    return load_positions_from_json(path, source="poly-tracker")
