"""PS4 Tests: Self-Learning UI Management Model (signals, UCB1 policy, reset, and causal evaluation)."""

from __future__ import annotations

from tests.conftest import auth_headers
from ui_adaptation.policy import SelfLearningUIManager, compute_friction_and_reward


def test_friction_and_reward_scoring():
    low_friction, high_reward = compute_friction_and_reward(
        [{"signalType": "decision_completed", "decisionTimeMs": 2000}]
    )
    high_friction, low_reward = compute_friction_and_reward(
        [
            {"signalType": "why_clicked"},
            {"signalType": "json_toggled"},
            {"signalType": "edit_abandoned"},
            {"signalType": "file_undo"},
        ]
    )
    assert low_friction < high_friction
    assert high_reward > low_reward


def test_bandit_learns_lower_friction_arm_and_supports_reset(firestore_db):
    mgr = SelfLearningUIManager(firestore_db, rng_seed=7)
    uid = "uid-alice"
    ctx = "deliverable_ready"

    # Train: balanced has high friction, deliverable_wide has low friction, clarity_expanded medium
    for _ in range(4):
        mgr.record_episode_reward(
            uid,
            arm_id="balanced",
            context=ctx,
            signals=[{"signalType": "why_clicked"}, {"signalType": "file_undo"}],
        )
        mgr.record_episode_reward(
            uid,
            arm_id="deliverable_wide",
            context=ctx,
            signals=[{"signalType": "decision_completed", "decisionTimeMs": 1500}],
        )
        mgr.record_episode_reward(
            uid,
            arm_id="clarity_expanded",
            context=ctx,
            signals=[{"signalType": "json_toggled"}],
        )

    chosen = mgr.select_ui_config(uid, experiment_arm="adaptive", has_files=True)
    assert chosen["id"] == "deliverable_wide"
    assert chosen["experimentArm"] == "adaptive"

    static_cfg = mgr.select_ui_config(uid, experiment_arm="static", has_files=True)
    assert static_cfg["id"] == "balanced"
    assert static_cfg["experimentArm"] == "static"

    mgr.reset_user_policy(uid)
    assert mgr.get_or_init_state(uid)["totalUpdates"] == 0


def test_ui_adaptation_endpoints_and_causal_report(client):
    # Create one Static session with high friction and one Adaptive session with low friction
    p_static = client.post(
        "/api/projects",
        json={"title": "Static Run", "goal": "Test static UI"},
        headers=auth_headers("token-alice"),
    ).get_json()["project"]["id"]

    p_adapt = client.post(
        "/api/projects",
        json={"title": "Adaptive Run", "goal": "Test adaptive UI"},
        headers=auth_headers("token-alice"),
    ).get_json()["project"]["id"]

    pol_res = client.get(
        f"/api/projects/{p_adapt}/ui-policy?experimentArm=adaptive",
        headers=auth_headers("token-alice"),
    )
    assert pol_res.status_code == 200
    assert "layout" in pol_res.get_json()["policy"]

    # Before static signals exist, causal report says not_enough_data
    rep1 = client.get("/api/ui-evaluation/causal-report", headers=auth_headers("token-alice"))
    assert rep1.get_json()["status"] == "not_enough_data"

    # Log signals for both arms
    for sig in ["why_clicked", "edit_abandoned", "file_undo"]:
        client.post(
            f"/api/projects/{p_static}/ui-signals",
            json={"signalType": sig, "experimentArm": "static", "armId": "balanced"},
            headers=auth_headers("token-alice"),
        )
    client.post(
        f"/api/projects/{p_adapt}/ui-signals",
        json={"signalType": "decision_completed", "decisionTimeMs": 1200, "experimentArm": "adaptive", "armId": "deliverable_wide"},
        headers=auth_headers("token-alice"),
    )

    rep2 = client.get("/api/ui-evaluation/causal-report", headers=auth_headers("token-alice")).get_json()
    assert rep2["status"] == "measured_comparison"
    assert rep2["improvedOverStatic"] is True
    assert rep2["arms"]["adaptive"]["medianFriction"] < rep2["arms"]["static"]["medianFriction"]

    reset_res = client.post(
        f"/api/projects/{p_adapt}/ui-policy/reset",
        json={},
        headers=auth_headers("token-alice"),
    )
    assert reset_res.status_code == 200
    assert reset_res.get_json()["reset"] is True


def test_generated_html_automatically_embeds_ps4_adaptive_runtime(app):
    from permissions.executors import GuardedExecutor
    from permissions.state_machine import PermissionStateMachine

    repo = app.extensions["repository"]
    gate = PermissionStateMachine(repo)
    executor = GuardedExecutor(repo, gate)
    proj = repo.create_project("uid-alice", "Shop UI", "Build interactive store")

    prop = gate.propose_action(
        "uid-alice",
        proj["id"],
        agent="developer",
        action_type="file_create",
        content={
            "path": "index.html",
            "content": "<html><body><main><div class='card'>A</div><div class='card'>B</div></main></body></html>",
        },
        reason="Create store page",
        confidence=0.9,
    )
    ap = gate.approve_action("uid-alice", proj["id"], prop["id"], prop["contentHash"])
    executor.execute_action("uid-alice", proj["id"], prop["id"], ap["approvalId"])

    saved_file = repo.list_files("uid-alice", proj["id"])[0]
    assert "akyrux-ps4-runtime" in saved_file["content"]
    assert "PS4 Adaptive: ON" in saved_file["content"]
