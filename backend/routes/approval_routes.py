"""Approval, edit, rejection, and provenance explanation endpoints."""

from __future__ import annotations

from flask import Blueprint, current_app, g, jsonify, request

from auth.middleware import AuthError, require_auth, verify_project_ownership
from permissions.state_machine import PermissionViolationError

approval_bp = Blueprint("approvals", __name__, url_prefix="/api/projects/<project_id>/actions")


@approval_bp.route("/<action_id>/approve", methods=["POST"])
@require_auth
def approve_action(project_id: str, action_id: str):
    repo = current_app.extensions["repository"]
    try:
        verify_project_ownership(repo, g.uid, project_id)
    except AuthError as exc:
        return jsonify({"error": exc.message}), exc.status_code

    body = request.get_json(silent=True) or {}
    expected_hash = body.get("contentHash")
    orch = current_app.extensions["orchestrator"]
    try:
        executed = orch.approve_and_execute(
            g.uid, project_id, action_id, expected_content_hash=expected_hash
        )
        return jsonify({"action": executed}), 200
    except KeyError as exc:
        return jsonify({"error": str(exc)}), 404
    except PermissionViolationError as exc:
        return jsonify({"error": str(exc)}), 409


@approval_bp.route("/<action_id>/edit", methods=["POST"])
@require_auth
def edit_action(project_id: str, action_id: str):
    repo = current_app.extensions["repository"]
    try:
        verify_project_ownership(repo, g.uid, project_id)
    except AuthError as exc:
        return jsonify({"error": exc.message}), exc.status_code

    body = request.get_json(silent=True) or {}
    if "editedContent" not in body:
        return jsonify({"error": "editedContent is required."}), 400
    edit_note = str(body.get("editNote", "")).strip()

    orch = current_app.extensions["orchestrator"]
    try:
        result = orch.edit_and_execute(
            g.uid, project_id, action_id, body["editedContent"], edit_note=edit_note
        )
        return jsonify({"action": result}), 200
    except KeyError as exc:
        return jsonify({"error": str(exc)}), 404
    except PermissionViolationError as exc:
        return jsonify({"error": str(exc)}), 409


@approval_bp.route("/<action_id>/reject", methods=["POST"])
@require_auth
def reject_action(project_id: str, action_id: str):
    repo = current_app.extensions["repository"]
    try:
        verify_project_ownership(repo, g.uid, project_id)
    except AuthError as exc:
        return jsonify({"error": exc.message}), exc.status_code

    body = request.get_json(silent=True) or {}
    reason = str(body.get("reason", "")).strip()
    if not reason:
        return jsonify({"error": "A rejection reason is required."}), 400

    orch = current_app.extensions["orchestrator"]
    try:
        result = orch.reject_and_repropose(g.uid, project_id, action_id, reason)
        return jsonify(result), 200
    except KeyError as exc:
        return jsonify({"error": str(exc)}), 404
    except (PermissionViolationError, ValueError) as exc:
        return jsonify({"error": str(exc)}), 409


@approval_bp.route("/<action_id>/why", methods=["GET"])
@require_auth
def explain_action(project_id: str, action_id: str):
    repo = current_app.extensions["repository"]
    try:
        verify_project_ownership(repo, g.uid, project_id)
    except AuthError as exc:
        return jsonify({"error": exc.message}), exc.status_code

    orch = current_app.extensions["orchestrator"]
    try:
        info = orch.explain_why(g.uid, project_id, action_id)
        return jsonify(info), 200
    except KeyError as exc:
        return jsonify({"error": str(exc)}), 404
