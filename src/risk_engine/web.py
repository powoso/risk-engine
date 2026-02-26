from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

from flask import Flask, jsonify, render_template, request, send_from_directory

from .engine import RiskEngine
from .models import BetCheckRequest


DEFAULT_DB_PATH = Path.home() / ".risk_engine" / "risk_engine.db"
DEFAULT_REPORTS_DIR = Path.home() / ".risk_engine" / "reports"


def _as_float(payload: dict[str, object], key: str) -> float | None:
    value = payload.get(key)
    if value is None or value == "":
        return None
    return float(value)


def _as_int(payload: dict[str, object], key: str, default: int) -> int:
    value = payload.get(key)
    if value is None or value == "":
        return default
    return int(value)


def _as_bool(payload: dict[str, object], key: str, default: bool = False) -> bool:
    value = payload.get(key)
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def create_app(db_path: str | Path | None = None, reports_dir: str | Path | None = None) -> Flask:
    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.config["RISK_DB_PATH"] = str(Path(db_path) if db_path else DEFAULT_DB_PATH)

    report_root = Path(reports_dir) if reports_dir else DEFAULT_REPORTS_DIR
    report_root.mkdir(parents=True, exist_ok=True)
    app.config["RISK_REPORTS_DIR"] = str(report_root)

    def _engine() -> RiskEngine:
        return RiskEngine(db_path=app.config["RISK_DB_PATH"])

    @app.route("/")
    def index() -> str:
        return render_template("index.html")

    @app.route("/health")
    def health() -> tuple[dict[str, str], int]:
        return {"status": "ok"}, 200

    @app.route("/api/dashboard", methods=["GET"])
    def dashboard() -> tuple[dict[str, object], int]:
        engine = _engine()
        try:
            return engine.dashboard(), 200
        finally:
            engine.close()

    @app.route("/api/check", methods=["POST"])
    def check() -> tuple[dict[str, object], int]:
        payload = request.get_json(silent=True) or {}

        probability = _as_float(payload, "new_bet")
        size = _as_float(payload, "size")
        edge = _as_float(payload, "edge")
        odds = _as_float(payload, "odds")

        if probability is None or size is None:
            return {"error": "Both new_bet and size are required"}, 400
        if edge is None and odds is None:
            return {"error": "Provide either edge or odds"}, 400

        req = BetCheckRequest(
            probability=probability,
            edge=edge,
            odds=odds,
            size=size,
            category=str(payload.get("category", "uncategorized")),
            time_horizon=str(payload.get("time_horizon", "unspecified")),
            correlation_cluster=str(payload.get("cluster", payload.get("correlation_cluster", "uncategorized"))),
        )

        engine = _engine()
        try:
            return engine.check_new_bet(req), 200
        finally:
            engine.close()

    @app.route("/api/simulate", methods=["POST"])
    def simulate() -> tuple[dict[str, object], int]:
        payload = request.get_json(silent=True) or {}
        sims = _as_int(payload, "sims", default=10000)
        sims = max(100, sims)

        reports_path = Path(app.config["RISK_REPORTS_DIR"])
        histogram_path = reports_path / "monte_carlo_hist_latest.png"

        engine = _engine()
        try:
            result = engine.simulate(n_sims=sims, histogram_path=histogram_path)
        finally:
            engine.close()

        result["histogram_url"] = f"/reports/{Path(result['histogram_path']).name}"
        return result, 200

    @app.route("/api/import", methods=["POST"])
    def import_positions() -> tuple[dict[str, object], int]:
        payload = request.get_json(silent=True) or {}
        payload_text = str(payload.get("payload", "")).strip()
        if not payload_text:
            return {"error": "payload is required"}, 400

        source = str(payload.get("source", "json"))
        replace = _as_bool(payload, "replace", default=False)

        try:
            json.loads(payload_text)
        except json.JSONDecodeError as exc:
            return {"error": f"Invalid JSON: {exc}"}, 400

        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as temp_file:
            temp_path = Path(temp_file.name)
            temp_file.write(payload_text)

        engine = _engine()
        try:
            imported = engine.import_json(path=temp_path, replace=replace, source=source)
        finally:
            engine.close()
            temp_path.unlink(missing_ok=True)

        return {"imported": imported, "source": source, "replace": replace}, 200

    @app.route("/api/config", methods=["GET", "POST"])
    def config() -> tuple[dict[str, object], int]:
        engine = _engine()
        try:
            cfg = engine.config()
            if request.method == "POST":
                payload = request.get_json(silent=True) or {}

                for name in (
                    "bankroll",
                    "max_bet_pct",
                    "max_category_pct",
                    "max_total_open_pct",
                    "max_drawdown_pct",
                    "drawdown_reduction_pct",
                    "daily_loss_limit_pct",
                    "losing_streak_step",
                    "winning_streak_step",
                ):
                    value = _as_float(payload, name)
                    if value is None:
                        continue
                    if name == "bankroll":
                        cfg.bankroll = value
                    elif name == "max_bet_pct":
                        cfg.risk_limits.max_bet_pct = value
                    elif name == "max_category_pct":
                        cfg.risk_limits.max_category_pct = value
                    elif name == "max_total_open_pct":
                        cfg.risk_limits.max_total_open_pct = value
                    elif name == "max_drawdown_pct":
                        cfg.drawdown.max_drawdown_pct = value
                    elif name == "drawdown_reduction_pct":
                        cfg.drawdown.drawdown_reduction_pct = value
                    elif name == "daily_loss_limit_pct":
                        cfg.drawdown.daily_loss_limit_pct = value
                    elif name == "losing_streak_step":
                        cfg.kelly.losing_streak_step = value
                    elif name == "winning_streak_step":
                        cfg.kelly.winning_streak_step = value

                cooldown_hours = _as_int(payload, "cooldown_hours", default=cfg.drawdown.cooldown_hours)
                cfg.drawdown.cooldown_hours = cooldown_hours

                engine.set_config(cfg)

            return cfg.to_dict(), 200
        finally:
            engine.close()

    @app.route("/reports/<path:filename>")
    def reports(filename: str):
        return send_from_directory(app.config["RISK_REPORTS_DIR"], filename)

    @app.errorhandler(Exception)
    def handle_exception(exc: Exception):  # type: ignore[override]
        return jsonify({"error": str(exc)}), 500

    return app


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="risk-engine-web", description="Web UI for risk-engine")
    parser.add_argument("--db", default=str(DEFAULT_DB_PATH), help="SQLite database path")
    parser.add_argument("--reports-dir", default=str(DEFAULT_REPORTS_DIR), help="Directory for generated reports")
    parser.add_argument("--host", default="127.0.0.1", help="Host bind address")
    parser.add_argument("--port", default=8787, type=int, help="HTTP port")
    parser.add_argument("--debug", action="store_true", help="Enable Flask debug mode")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    app = create_app(db_path=args.db, reports_dir=args.reports_dir)
    app.run(host=args.host, port=args.port, debug=args.debug)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
