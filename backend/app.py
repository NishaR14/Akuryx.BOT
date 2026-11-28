"""Flask application factory for Akyrux.BoT backend."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Callable

from flask import Flask, jsonify
from flask_cors import CORS

# Ensure backend directory is importable regardless of working directory
BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from agents.gemini_client import GeminiClientWrapper
from agents.orchestrator import AgentOrchestrator
from config import AppConfig, get_config
from db.firestore_client import init_firestore
from db.repository import FirestoreRepository
from routes.approval_routes import approval_bp
from routes.auth_routes import auth_bp
from routes.evaluation_routes import eval_bp
from routes.project_routes import project_bp
from routes.session_routes import session_bp
from routes.ui_adaptation_routes import ui_bp


def create_app(
    config_overrides: dict[str, Any] | None = None,
    token_verifier: Callable[[str], dict[str, Any]] | None = None,
    firestore_db: Any = None,
    gemini_client: GeminiClientWrapper | None = None,
) -> Flask:
    """Create and configure the Flask application."""
    cfg: AppConfig = get_config(config_overrides)
    app = Flask(__name__)
    app.config["APP_CONFIG"] = cfg

    allowed_origins = [o.strip() for o in cfg.cors_origin.split(",") if o.strip()]
    if cfg.flask_env == "development":
        for dev_origin in [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:5174",
            "http://127.0.0.1:5174",
        ]:
            if dev_origin not in allowed_origins:
                allowed_origins.append(dev_origin)

    CORS(
        app,
        resources={r"/api/*": {"origins": allowed_origins}},
        supports_credentials=True,
        allow_headers=["Content-Type", "Authorization"],
    )

    db = firestore_db if firestore_db is not None else init_firestore(cfg)
    repo = FirestoreRepository(db, chunk_bytes=cfg.firestore_chunk_bytes)
    gemini = gemini_client or GeminiClientWrapper(
        api_key=cfg.gemini_api_key, model_id=cfg.gemini_model
    )
    orchestrator = AgentOrchestrator(
        repo=repo,
        gemini=gemini,
        max_rounds=cfg.max_agent_rounds,
        max_pending=cfg.max_pending_proposals,
    )

    app.extensions["db"] = db
    app.extensions["repository"] = repo
    app.extensions["gemini"] = gemini
    app.extensions["orchestrator"] = orchestrator
    if token_verifier is not None:
        app.extensions["token_verifier"] = token_verifier

    app.register_blueprint(auth_bp)
    app.register_blueprint(project_bp)
    app.register_blueprint(session_bp)
    app.register_blueprint(approval_bp)
    app.register_blueprint(eval_bp)
    app.register_blueprint(ui_bp)

    @app.route("/api/health", methods=["GET"])
    def health():
        return jsonify({"status": "ok", "model": cfg.gemini_model}), 200

    @app.errorhandler(Exception)
    def handle_unexpected_error(exc: Exception):
        msg = str(exc)
        if "429" in msg or "ResourceExhausted" in type(exc).__name__:
            return jsonify({"error": "Database or API quota temporarily reached (429). Wait a moment and click Retry."}), 429
        return jsonify({"error": f"Server error: {msg}"}), 500

    return app


if __name__ == "__main__":
    app = create_app()
    cfg: AppConfig = app.config["APP_CONFIG"]
    app.run(host="0.0.0.0", port=cfg.port, debug=cfg.flask_env == "development")
