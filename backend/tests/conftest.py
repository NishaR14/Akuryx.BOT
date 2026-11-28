"""Shared pytest fixtures for Akyrux.BoT backend tests."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import create_app
from db.firestore_client import InMemoryFirestoreClient


FAKE_TOKENS = {
    "token-alice": {"uid": "uid-alice", "email": "alice@example.com", "name": "Alice"},
    "token-bob": {"uid": "uid-bob", "email": "bob@example.com", "name": "Bob"},
}


def fake_verifier(token: str) -> dict:
    if token not in FAKE_TOKENS:
        raise ValueError("Invalid Firebase ID token")
    return FAKE_TOKENS[token]


@pytest.fixture()
def firestore_db():
    return InMemoryFirestoreClient()


@pytest.fixture()
def app(firestore_db):
    return create_app(
        config_overrides={"testing": True, "gemini_api_key": "test-key"},
        token_verifier=fake_verifier,
        firestore_db=firestore_db,
    )


@pytest.fixture()
def client(app):
    return app.test_client()


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}
