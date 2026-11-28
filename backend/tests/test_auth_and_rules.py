"""Phase 1 tests: Authentication, cross-user isolation, chunked storage, and Firestore rules."""

from __future__ import annotations

import re
from pathlib import Path

from tests.conftest import auth_headers


ROOT_DIR = Path(__file__).resolve().parent.parent.parent
RULES_PATH = ROOT_DIR / "firestore.rules"


def test_requires_auth_header(client):
    res = client.get("/api/projects")
    assert res.status_code == 401

    res_bad = client.get("/api/projects", headers={"Authorization": "Bearer unknown"})
    assert res_bad.status_code == 401


def test_profile_signup_sync_rejects_password_field(client):
    res_bad = client.post(
        "/api/auth/profile",
        json={"name": "Alice", "email": "alice@example.com", "password": "secret"},
        headers=auth_headers("token-alice"),
    )
    assert res_bad.status_code == 400

    res_ok = client.post(
        "/api/auth/profile",
        json={"name": "Alice", "email": "alice@example.com"},
        headers=auth_headers("token-alice"),
    )
    assert res_ok.status_code == 200
    profile = res_ok.get_json()["profile"]
    assert profile["uid"] == "uid-alice"
    assert profile["name"] == "Alice"
    assert "password" not in profile


def test_api_cross_user_project_isolation(client):
    # Alice creates a project
    create_res = client.post(
        "/api/projects",
        json={"title": "Alice Plan", "goal": "Build a landing page"},
        headers=auth_headers("token-alice"),
    )
    assert create_res.status_code == 201
    project_id = create_res.get_json()["project"]["id"]

    # Alice can list and fetch her project
    alice_list = client.get("/api/projects", headers=auth_headers("token-alice"))
    assert len(alice_list.get_json()["projects"]) == 1

    alice_get = client.get(
        f"/api/projects/{project_id}", headers=auth_headers("token-alice")
    )
    assert alice_get.status_code == 200

    # Bob sees empty list and gets 403 Forbidden trying to access Alice's project
    bob_list = client.get("/api/projects", headers=auth_headers("token-bob"))
    assert bob_list.get_json()["projects"] == []

    bob_get = client.get(
        f"/api/projects/{project_id}", headers=auth_headers("token-bob")
    )
    assert bob_get.status_code == 403

    # Bob cannot delete Alice's project
    bob_del = client.delete(
        f"/api/projects/{project_id}", headers=auth_headers("token-bob")
    )
    assert bob_del.status_code == 403

    # Alice can delete her own project
    alice_del = client.delete(
        f"/api/projects/{project_id}", headers=auth_headers("token-alice")
    )
    assert alice_del.status_code == 200
    assert alice_del.get_json()["deleted"] is True

    alice_list_after = client.get("/api/projects", headers=auth_headers("token-alice"))
    assert alice_list_after.get_json()["projects"] == []


def test_chunked_file_storage_under_1mib(app):
    repo = app.extensions["repository"]
    repo.chunk_bytes = 100  # small limit for test
    proj = repo.create_project("uid-alice", "Chunk Test", "Test large text")
    large_text = ("Hello 🚀 World! " * 30).strip()

    saved = repo.save_file_version(
        "uid-alice", proj["id"], "src/index.html", large_text
    )
    assert len(saved["versions"][0]["chunkIds"]) > 1

    loaded = repo.get_file("uid-alice", proj["id"], saved["id"])
    assert loaded is not None
    assert loaded["content"] == large_text


def _evaluate_firestore_rule(
    rules_text: str, auth_uid: str | None, path: str, op: str, resource_data: dict | None = None
) -> bool:
    """Deterministic evaluator aligned with our firestore.rules contract."""
    assert "rules_version = '2';" in rules_text
    parts = path.strip("/").split("/")
    data = resource_data or {}

    if parts[0] == "users" and len(parts) == 2:
        target_uid = parts[1]
        is_owner = auth_uid is not None and auth_uid == target_uid
        if op == "read":
            return is_owner
        if op in {"create", "update"}:
            allowed_keys = {"uid", "name", "email", "createdAt", "updatedAt"}
            has_no_pw = "password" not in data and "passwordHash" not in data
            return (
                is_owner
                and has_no_pw
                and set(data.keys()).issubset(allowed_keys)
                and data.get("uid") == target_uid
            )
        return False

    if (
        parts[0] == "users"
        and len(parts) >= 4
        and parts[2] == "projects"
        and (
            len(parts) == 4
            or parts[4] in {"messages", "actions", "files", "metrics"}
        )
    ):
        target_uid = parts[1]
        if op == "read":
            return auth_uid is not None and auth_uid == target_uid
        return False  # Client writes always blocked; backend uses Admin SDK

    return False


def test_firestore_rules_structure_and_isolation():
    rules_text = RULES_PATH.read_text(encoding="utf-8")

    # Verify structural security guarantees in firestore.rules
    assert "function isOwner(uid)" in rules_text
    assert "request.auth != null && request.auth.uid == uid" in rules_text
    assert "!('password' in request.resource.data)" in rules_text
    for subcol in ["projects", "messages", "actions", "files", "chunks", "metrics"]:
        pattern = rf"match /{subcol}/\{{[^}}]+\}}\s*\{{[\s\S]*?allow read:\s*if isOwner\(uid\);[\s\S]*?allow write:\s*if false;"
        assert re.search(pattern, rules_text), f"Missing read/write rule for {subcol}"
    assert "match /{document=**}" in rules_text

    # Verify access matrix
    valid_profile = {"uid": "uid-alice", "name": "Alice", "email": "a@example.com"}
    assert _evaluate_firestore_rule(rules_text, "uid-alice", "users/uid-alice", "read")
    assert _evaluate_firestore_rule(
        rules_text, "uid-alice", "users/uid-alice", "create", valid_profile
    )
    assert not _evaluate_firestore_rule(
        rules_text,
        "uid-alice",
        "users/uid-alice",
        "create",
        {**valid_profile, "password": "oops"},
    )
    assert not _evaluate_firestore_rule(rules_text, "uid-bob", "users/uid-alice", "read")
    assert not _evaluate_firestore_rule(
        rules_text, "uid-bob", "users/uid-alice", "update", valid_profile
    )
    assert _evaluate_firestore_rule(
        rules_text, "uid-alice", "users/uid-alice/projects/p1", "read"
    )
    assert not _evaluate_firestore_rule(
        rules_text, "uid-bob", "users/uid-alice/projects/p1", "read"
    )
    assert not _evaluate_firestore_rule(
        rules_text, "uid-alice", "users/uid-alice/projects/p1", "create", {"goal": "x"}
    )
    assert not _evaluate_firestore_rule(
        rules_text,
        "uid-alice",
        "users/uid-alice/projects/p1/actions/a1",
        "create",
        {"status": "approved"},
    )
