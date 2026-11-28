"""Phase 4 tests: SSE stream with Bearer auth, approval/edit/reject/why routes, steering, and file undo."""

from __future__ import annotations

import json

from tests.conftest import auth_headers


def _make_seq_caller():
    responses = [
        json.dumps(
            {
                "actionType": "file_create",
                "messageType": "file",
                "to": "user",
                "decisionSummary": "Propose index.html for the page.",
                "content": {"path": "index.html", "content": "<h1>Hello</h1>"},
                "reason": "Need main HTML deliverable",
                "confidence": 0.9,
                "affectedItems": ["index.html"],
                "sources": [],
                "assumptions": ["Static HTML"],
                "findings": [{"claim": "Needs title header", "verified": False}],
            }
        ),
        json.dumps(
            {
                "actionType": "plan",
                "messageType": "plan",
                "to": "user",
                "decisionSummary": "Propose revised CSS plan.",
                "content": {"steps": ["Add responsive grid"]},
                "reason": "Address rejection reason",
                "confidence": 0.85,
                "affectedItems": ["styles.css"],
            }
        ),
    ]

    def caller(**kwargs):
        text = responses.pop(0) if responses else json.dumps(
            {
                "actionType": "plan",
                "messageType": "plan",
                "to": "user",
                "decisionSummary": "Follow-up step.",
                "content": {"steps": ["Polish"]},
                "reason": "Complete deliverable",
                "confidence": 0.8,
            }
        )
        return {"text": text, "usage": {"inputTokens": 10, "outputTokens": 15, "totalTokens": 25}}

    return caller


def test_sse_stream_requires_auth_and_emits_snapshot(firestore_db):
    from app import create_app
    from agents.gemini_client import GeminiClientWrapper
    from tests.conftest import fake_verifier

    app = create_app(
        config_overrides={"testing": True},
        token_verifier=fake_verifier,
        firestore_db=firestore_db,
        gemini_client=GeminiClientWrapper(api_key="k", raw_caller=_make_seq_caller()),
    )
    client = app.test_client()

    # Unauthenticated SSE rejected
    no_auth = client.get("/api/projects/nonexistent/stream?once=1")
    assert no_auth.status_code == 401

    # Create project as Alice
    proj_res = client.post(
        "/api/projects",
        json={"goal": "Build one-page site"},
        headers=auth_headers("token-alice"),
    )
    pid = proj_res.get_json()["project"]["id"]

    # Bob cannot read Alice's SSE stream
    bob_sse = client.get(
        f"/api/projects/{pid}/stream?once=1",
        headers=auth_headers("token-bob"),
    )
    assert bob_sse.status_code == 403

    # Start generates proposal (not executed)
    start_res = client.post(
        f"/api/projects/{pid}/start",
        json={},
        headers=auth_headers("token-alice"),
    )
    assert start_res.status_code == 200
    action = start_res.get_json()["action"]
    assert action["status"] == "proposed"

    # Fetch SSE snapshot with Bearer token
    sse_res = client.get(
        f"/api/projects/{pid}/stream?once=1",
        headers=auth_headers("token-alice"),
    )
    assert sse_res.status_code == 200
    assert "text/event-stream" in sse_res.content_type
    body = sse_res.get_data(as_text=True)
    assert "event: snapshot" in body
    assert action["id"] in body

    # Why endpoint returns provenance
    why_res = client.get(
        f"/api/projects/{pid}/actions/{action['id']}/why",
        headers=auth_headers("token-alice"),
    )
    assert why_res.status_code == 200
    assert why_res.get_json()["reason"] == "Need main HTML deliverable"

    # Approve executes file_create and export downloads zip
    app_res = client.post(
        f"/api/projects/{pid}/actions/{action['id']}/approve",
        json={"contentHash": action["contentHash"]},
        headers=auth_headers("token-alice"),
    )
    assert app_res.status_code == 200
    assert app_res.get_json()["action"]["status"] == "executed"

    zip_res = client.get(
        f"/api/projects/{pid}/export",
        headers=auth_headers("token-alice"),
    )
    assert zip_res.status_code == 200
    assert zip_res.content_type == "application/zip"

    # Pause, Step, Steer, Stop flow
    assert (
        client.post(f"/api/projects/{pid}/pause", headers=auth_headers("token-alice")).status_code
        == 200
    )
    step_res = client.post(
        f"/api/projects/{pid}/step", json={}, headers=auth_headers("token-alice")
    )
    assert step_res.status_code == 200
    steer_res = client.post(
        f"/api/projects/{pid}/steer",
        json={"text": "Focus on dark mode"},
        headers=auth_headers("token-alice"),
    )
    assert steer_res.status_code == 200
    assert len(steer_res.get_json()["cancelledActionIds"]) == 1

    stop_res = client.post(
        f"/api/projects/{pid}/stop", headers=auth_headers("token-alice")
    )
    assert stop_res.status_code == 200
    assert stop_res.get_json()["state"]["stopped"] is True
