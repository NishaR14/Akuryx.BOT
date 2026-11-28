"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")


@dataclass(frozen=True)
class AppConfig:
    """Immutable runtime configuration for Akyrux.BoT backend."""

    flask_env: str = os.getenv("FLASK_ENV", "development")
    port: int = int(os.getenv("PORT", "5000"))
    cors_origin: str = os.getenv("CORS_ORIGIN", "http://localhost:5173")
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "")
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
    firebase_service_account_path: str = os.getenv(
        "FIREBASE_SERVICE_ACCOUNT_PATH", ""
    )
    firebase_project_id: str = os.getenv("FIREBASE_PROJECT_ID", "")
    max_pending_proposals: int = 3
    max_agent_rounds: int = 6
    firestore_chunk_bytes: int = 800_000  # Safely below Firestore 1 MiB (1,048,576 B) limit
    testing: bool = False


def get_config(overrides: dict | None = None) -> AppConfig:
    """Return an AppConfig instance with optional test overrides."""
    base = AppConfig()
    if not overrides:
        return base
    data = {
        "flask_env": base.flask_env,
        "port": base.port,
        "cors_origin": base.cors_origin,
        "gemini_api_key": base.gemini_api_key,
        "gemini_model": base.gemini_model,
        "firebase_service_account_path": base.firebase_service_account_path,
        "firebase_project_id": base.firebase_project_id,
        "max_pending_proposals": base.max_pending_proposals,
        "max_agent_rounds": base.max_agent_rounds,
        "firestore_chunk_bytes": base.firestore_chunk_bytes,
        "testing": base.testing,
    }
    data.update(overrides)
    return AppConfig(**data)
