from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Iterable, Sequence

from .models import EngineConfig, Position


DEFAULT_DB_PATH = Path.home() / ".risk_engine" / "risk_engine.db"


class RiskDatabase:
    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path else DEFAULT_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.db_path)
        self._conn.row_factory = sqlite3.Row
        self._initialize()

    def _initialize(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS settings (
              key TEXT PRIMARY KEY,
              value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS positions (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              external_id TEXT,
              source TEXT NOT NULL DEFAULT 'json',
              market TEXT NOT NULL,
              side TEXT NOT NULL DEFAULT 'YES',
              category TEXT NOT NULL,
              time_horizon TEXT NOT NULL,
              correlation_cluster TEXT NOT NULL,
              stake REAL NOT NULL,
              entry_price REAL NOT NULL,
              current_price REAL,
              model_probability REAL,
              opened_at TEXT,
              status TEXT NOT NULL DEFAULT 'open',
              settled_at TEXT,
              realized_pnl REAL NOT NULL DEFAULT 0
            );

            CREATE INDEX IF NOT EXISTS idx_positions_status ON positions(status);
            CREATE INDEX IF NOT EXISTS idx_positions_category ON positions(category);
            CREATE INDEX IF NOT EXISTS idx_positions_settled_at ON positions(settled_at);
            """
        )
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def get_config(self) -> EngineConfig:
        row = self._conn.execute("SELECT value FROM settings WHERE key='engine_config'").fetchone()
        if not row:
            config = EngineConfig()
            self.set_config(config)
            return config
        return EngineConfig.from_dict(json.loads(row["value"]))

    def set_config(self, config: EngineConfig) -> None:
        payload = json.dumps(config.to_dict())
        self._conn.execute(
            """
            INSERT INTO settings(key, value)
            VALUES('engine_config', ?)
            ON CONFLICT(key) DO UPDATE SET value=excluded.value
            """,
            (payload,),
        )
        self._conn.commit()

    def save_positions(self, positions: Iterable[Position], replace: bool = False) -> int:
        if replace:
            self._conn.execute("DELETE FROM positions")
        rows: list[tuple[object, ...]] = []
        for p in positions:
            rows.append(
                (
                    p.external_id,
                    p.source,
                    p.market,
                    p.side,
                    p.category,
                    p.time_horizon,
                    p.correlation_cluster,
                    p.stake,
                    p.entry_price,
                    p.current_price,
                    p.model_probability,
                    p.opened_at,
                    p.status,
                    p.settled_at,
                    p.realized_pnl,
                )
            )
        self._conn.executemany(
            """
            INSERT INTO positions(
              external_id, source, market, side, category, time_horizon, correlation_cluster,
              stake, entry_price, current_price, model_probability, opened_at, status, settled_at, realized_pnl
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
        self._conn.commit()
        return len(rows)

    def fetch_positions(self, status: str | None = None) -> list[Position]:
        if status:
            result = self._conn.execute("SELECT * FROM positions WHERE status=?", (status,))
        else:
            result = self._conn.execute("SELECT * FROM positions")
        return [Position.from_row(row) for row in result.fetchall()]

    def fetch_settled_outcomes(self, limit: int | None = None) -> Sequence[sqlite3.Row]:
        sql = "SELECT * FROM positions WHERE status='settled' ORDER BY COALESCE(settled_at, opened_at, '') DESC"
        if limit:
            sql += " LIMIT ?"
            return self._conn.execute(sql, (limit,)).fetchall()
        return self._conn.execute(sql).fetchall()

    def execute(self, sql: str, params: tuple[object, ...] = ()) -> sqlite3.Cursor:
        return self._conn.execute(sql, params)

    @property
    def conn(self) -> sqlite3.Connection:
        return self._conn
