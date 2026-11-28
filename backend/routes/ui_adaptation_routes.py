"""Routes for Self-Learning UI Management Model: signals, policy, reset, and causal evaluation."""

from __future__ import annotations

import statistics
from typing import Any
from flask import Blueprint, current_app, g, jsonify, request

from auth.middleware import AuthError, require_auth, verify_project_ownership
from ui_adaptation.policy import SelfLearningUIManager, compute_friction_and_reward

ui_bp = Blueprint("ui_adaptation", __name__, url_prefix="/api")


def _get_manager() -> SelfLearningUIManager:
    mgr = current_app.extensions.get("ui_manager")
    if mgr is None:
        mgr = SelfLearningUIManager(current_app.extensions["db"])
        current_app.extensions["ui_manager"] = mgr
    return mgr


@ui_bp.route("/projects/<project_id>/ui-policy", methods=["GET"])
@require_auth
def get_ui_policy(project_id: str):
    """Return the active adaptive/static/placebo UI configuration for this project."""
    repo = current_app.extensions["repository"]
    try:
        project = verify_project_ownership(repo, g.uid, project_id)
    except AuthError as exc:
        return jsonify({"error": exc.message}), exc.status_code

    files = repo.list_files(g.uid, project_id)
    actions = repo.list_actions(g.uid, project_id)
    has_pending_questions = any(
        a.get("status") == "proposed"
        and isinstance(a.get("content"), dict)
        and a["content"].get("type") == "question"
        for a in actions
    )
    experiment_arm = request.args.get("experimentArm") or project.get("uiExperimentArm") or "adaptive"
    if request.args.get("experimentArm") and project.get("uiExperimentArm") != experiment_arm:
        repo.update_project(g.uid, project_id, {"uiExperimentArm": experiment_arm})
    mgr = _get_manager()
    config = mgr.select_ui_config(
        g.uid,
        experiment_arm=experiment_arm,
        has_files=len(files) > 0,
        has_pending_questions=has_pending_questions,
    )
    return jsonify({"policy": config}), 200


@ui_bp.route("/projects/<project_id>/ui-signals", methods=["POST"])
@require_auth
def log_ui_signal(project_id: str):
    """Log behavioral UX friction signals and update the self-learning policy."""
    repo = current_app.extensions["repository"]
    try:
        project = verify_project_ownership(repo, g.uid, project_id)
    except AuthError as exc:
        return jsonify({"error": exc.message}), exc.status_code

    body = request.get_json(silent=True) or {}
    signal_type = str(body.get("signalType", "")).strip()
    if not signal_type:
        return jsonify({"error": "signalType is required."}), 400

    arm_id = str(body.get("armId") or "balanced")
    context = str(body.get("context") or "planning")
    experiment_arm = str(body.get("experimentArm") or project.get("uiExperimentArm") or "adaptive")

    signal_doc = repo.save_metric(
        g.uid,
        project_id,
        {
            "eventType": "ui_signal",
            "signalType": signal_type,
            "armId": arm_id,
            "context": context,
            "experimentArm": experiment_arm,
            "decisionTimeMs": body.get("decisionTimeMs"),
        },
    )

    update_result = None
    if experiment_arm == "adaptive":
        mgr = _get_manager()
        update_result = mgr.record_episode_reward(
            g.uid,
            arm_id=arm_id,
            context=context,
            signals=[signal_doc],
        )

    return jsonify({"logged": signal_doc, "policyUpdate": update_result}), 201


@ui_bp.route("/projects/<project_id>/ui-policy/reset", methods=["POST"])
@require_auth
def reset_ui_policy(project_id: str):
    """Reset the user's learned UI policy back to static defaults."""
    repo = current_app.extensions["repository"]
    try:
        verify_project_ownership(repo, g.uid, project_id)
    except AuthError as exc:
        return jsonify({"error": exc.message}), exc.status_code

    mgr = _get_manager()
    state = mgr.reset_user_policy(g.uid)
    repo.save_metric(g.uid, project_id, {"eventType": "ui_policy_reset"})
    return jsonify({"reset": True, "state": state}), 200


@ui_bp.route("/ui-evaluation/causal-report", methods=["GET"])
@require_auth
def get_ui_causal_report():
    """Compare Static vs Random Placebo vs Self-Learning Adaptive UX friction from real logs."""
    repo = current_app.extensions["repository"]
    projects = repo.list_projects(g.uid)
    by_arm: dict[str, list[float]] = {"static": [], "random_placebo": [], "adaptive": []}

    for p in projects:
        ms = repo.list_metrics(g.uid, p["id"])
        signals = [m for m in ms if m.get("eventType") == "ui_signal"]
        if not signals:
            continue
        arm = signals[-1].get("experimentArm") or p.get("uiExperimentArm") or "adaptive"
        if arm not in by_arm:
            continue
        friction, _ = compute_friction_and_reward(signals)
        by_arm[arm].append(friction)

    if len(by_arm["static"]) < 1 or len(by_arm["adaptive"]) < 1:
        return jsonify(
            {
                "status": "not_enough_data",
                "counts": {k: len(v) for k, v in by_arm.items()},
                "message": "Need at least 1 Static UI and 1 Adaptive UI session with logged signals.",
            }
        ), 200

    def _summ(vals: list[float]) -> dict[str, Any] | None:
        if not vals:
            return None
        return {
            "n": len(vals),
            "medianFriction": round(statistics.median(vals), 3),
            "meanFriction": round(sum(vals) / len(vals), 3),
        }

    static_s = _summ(by_arm["static"])
    adaptive_s = _summ(by_arm["adaptive"])
    placebo_s = _summ(by_arm["random_placebo"])
    improved_vs_static = (
        adaptive_s["medianFriction"] < static_s["medianFriction"]
        if (adaptive_s and static_s)
        else False
    )
    improved_vs_placebo = (
        adaptive_s["medianFriction"] < placebo_s["medianFriction"]
        if (adaptive_s and placebo_s)
        else None
    )

    return jsonify(
        {
            "status": "measured_comparison",
            "arms": {
                "static": static_s,
                "random_placebo": placebo_s,
                "adaptive": adaptive_s,
            },
            "improvedOverStatic": improved_vs_static,
            "improvedOverRandomPlacebo": improved_vs_placebo,
        }
    ), 200
