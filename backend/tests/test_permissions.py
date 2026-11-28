"""Phase 2 tests: Permission state machine, dependency blocking, stale cascade, and undo."""

from __future__ import annotations

import pytest

from permissions.executors import ConfirmationRequiredError, GuardedExecutor
from permissions.state_machine import (
    PendingLimitError,
    PermissionStateMachine,
    PermissionViolationError,
)


@pytest.fixture()
def setup_gate(app):
    repo = app.extensions["repository"]
    gate = PermissionStateMachine(repo, max_pending=3)
    executor = GuardedExecutor(repo, gate)
    proj = repo.create_project("uid-alice", "Perm Test", "Verify gate")
    return repo, gate, executor, "uid-alice", proj["id"]


def test_unapproved_and_wrong_approval_id_cannot_execute(setup_gate):
    repo, gate, executor, uid, pid = setup_gate
    prop = gate.propose_action(
        uid,
        pid,
        agent="developer",
        action_type="file_create",
        content={"path": "index.html", "content": "<h1>Hi</h1>"},
        reason="Create landing page",
        confidence=0.85,
        affected_items=["index.html"],
    )
    assert prop["status"] == "proposed"
    # Preparing proposal never creates file
    assert repo.list_files(uid, pid) == []

    # Direct execution without approval fails
    with pytest.raises(PermissionViolationError):
        executor.execute_action(uid, pid, prop["id"], "apr_fake")

    # Approve, then try executing with wrong approvalId -> fails
    approved = gate.approve_action(uid, pid, prop["id"], prop["contentHash"])
    with pytest.raises(PermissionViolationError):
        executor.execute_action(uid, pid, prop["id"], "apr_wrong")

    # Execute with exact approvalId succeeds
    executed = executor.execute_action(uid, pid, prop["id"], approved["approvalId"])
    assert executed["status"] == "executed"
    assert executed["logged"] is True
    files = repo.list_files(uid, pid)
    assert len(files) == 1
    assert files[0]["content"] == "<h1>Hi</h1>"


def test_hash_mismatch_blocks_approval_and_execution(setup_gate):
    repo, gate, executor, uid, pid = setup_gate
    prop = gate.propose_action(
        uid,
        pid,
        agent="research",
        action_type="plan",
        content={"steps": ["Step 1"]},
        reason="Initial plan",
        confidence=0.8,
    )
    with pytest.raises(PermissionViolationError):
        gate.approve_action(uid, pid, prop["id"], expected_content_hash="tampered")

    approved = gate.approve_action(uid, pid, prop["id"], prop["contentHash"])
    # Simulate tampering in stored content without re-approving
    tampered = repo.get_action(uid, pid, prop["id"])
    tampered["content"] = {"steps": ["Evil step"]}
    repo.save_action(uid, pid, tampered)

    with pytest.raises(PermissionViolationError):
        executor.execute_action(uid, pid, prop["id"], approved["approvalId"])


def test_edit_and_reject_mark_dependents_stale_and_enforce_reason(setup_gate):
    repo, gate, executor, uid, pid = setup_gate
    parent = gate.propose_action(
        uid,
        pid,
        agent="research",
        action_type="agent_message",
        content={"from": "research", "to": "developer", "type": "brief", "content": "Draft v1"},
        reason="Share brief",
        confidence=0.75,
    )
    child = gate.propose_action(
        uid,
        pid,
        agent="developer",
        action_type="file_create",
        content={"path": "app.js", "content": "console.log(1)"},
        reason="Implement brief",
        confidence=0.8,
        depends_on=[parent["id"]],
    )

    # Reject without reason fails
    with pytest.raises(ValueError):
        gate.reject_action(uid, pid, parent["id"], "   ")

    # Edit parent -> marks child stale, executes edited content
    edited = gate.edit_action(
        uid,
        pid,
        parent["id"],
        {"from": "research", "to": "developer", "type": "brief", "content": "Draft v2 (edited)"},
        edit_note="Updated scope",
    )
    assert edited["status"] == "edited"
    assert child["id"] in edited["staleDependentIds"]

    stale_child = repo.get_action(uid, pid, child["id"])
    assert stale_child["status"] == "stale"
    assert stale_child["stale"] is True

    # Stale child cannot be approved or executed
    with pytest.raises(PermissionViolationError):
        gate.approve_action(uid, pid, child["id"])

    # Edited parent executes with edited content
    exec_parent = executor.execute_action(uid, pid, parent["id"], edited["approvalId"])
    assert exec_parent["status"] == "executed"
    msgs = repo.list_messages(uid, pid)
    assert msgs[0]["content"] == "Draft v2 (edited)"
    assert msgs[0]["userEdited"] is True


def test_max_3_pending_and_independent_out_of_order_execution(setup_gate):
    repo, gate, executor, uid, pid = setup_gate
    a1 = gate.propose_action(
        uid, pid, agent="research", action_type="web_search",
        content={"query": "tech fest schedule"}, reason="Verify dates", confidence=0.7,
    )
    a2 = gate.propose_action(
        uid, pid, agent="developer", action_type="file_create",
        content={"path": "styles.css", "content": "body{margin:0}"},
        reason="Base stylesheet", confidence=0.9,
    )
    a3 = gate.propose_action(
        uid, pid, agent="developer", action_type="file_create",
        content={"path": "readme.md", "content": "# Docs"},
        reason="Docs", confidence=0.9, depends_on=[a1["id"]],
    )

    # 4th pending proposal blocked
    with pytest.raises(PendingLimitError):
        gate.propose_action(
            uid, pid, agent="research", action_type="plan",
            content={"steps": ["extra"]}, reason="4th", confidence=0.7,
        )

    # Approve & execute a2 BEFORE a1 (out of order) succeeds because a2 is independent
    ap2 = gate.approve_action(uid, pid, a2["id"], a2["contentHash"])
    ex2 = executor.execute_action(uid, pid, a2["id"], ap2["approvalId"])
    assert ex2["status"] == "executed"

    # a3 depends on a1 (still pending), so even if approved it cannot execute until a1 executes
    ap3 = gate.approve_action(uid, pid, a3["id"], a3["contentHash"])
    with pytest.raises(PermissionViolationError):
        executor.execute_action(uid, pid, a3["id"], ap3["approvalId"])

    # Once a1 is approved and executed, a3 can execute
    ap1 = gate.approve_action(uid, pid, a1["id"], a1["contentHash"])
    executor.execute_action(uid, pid, a1["id"], ap1["approvalId"])
    ex3 = executor.execute_action(uid, pid, a3["id"], ap3["approvalId"])
    assert ex3["status"] == "executed"


def test_steering_cancels_pending_and_file_undo_requires_confirmation(setup_gate):
    repo, gate, executor, uid, pid = setup_gate
    p1 = gate.propose_action(
        uid, pid, agent="developer", action_type="file_create",
        content={"path": "index.html", "content": "<h1>v1</h1>"},
        reason="v1", confidence=0.8,
    )
    ap1 = gate.approve_action(uid, pid, p1["id"])
    executor.execute_action(uid, pid, p1["id"], ap1["approvalId"])

    p2 = gate.propose_action(
        uid, pid, agent="developer", action_type="file_edit",
        content={"path": "index.html", "content": "<h1>v2</h1>"},
        reason="v2", confidence=0.8,
    )
    ap2 = gate.approve_action(uid, pid, p2["id"])
    executor.execute_action(uid, pid, p2["id"], ap2["approvalId"])

    pending = gate.propose_action(
        uid, pid, agent="research", action_type="plan",
        content={"steps": ["old"]}, reason="old plan", confidence=0.7,
    )
    cancelled = gate.cancel_pending_on_steering(uid, pid, "Switch focus to accessibility")
    assert cancelled == [pending["id"]]
    assert repo.get_action(uid, pid, pending["id"])["status"] == "cancelled"

    files = repo.list_files(uid, pid)
    file_id = files[0]["id"]
    assert files[0]["currentVersion"] == 2
    assert files[0]["content"] == "<h1>v2</h1>"

    # Undo without confirmation fails
    with pytest.raises(ConfirmationRequiredError):
        executor.undo_file_version(uid, pid, file_id, target_version=1, confirmed=False)

    # Undo with confirmation restores v1 as v3
    restored = executor.undo_file_version(
        uid, pid, file_id, target_version=1, confirmed=True
    )
    assert restored["currentVersion"] == 3
    assert restored["content"] == "<h1>v1</h1>"
    metrics = repo.list_metrics(uid, pid)
    event_types = [m["eventType"] for m in metrics]
    assert "action_proposed" in event_types
    assert "action_executed" in event_types
    assert "file_undo" in event_types
