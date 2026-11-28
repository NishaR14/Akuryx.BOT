"""Project CRUD endpoints with strict Firebase Auth ownership verification."""

from __future__ import annotations

from flask import Blueprint, current_app, g, jsonify, request
from auth.middleware import AuthError, require_auth, verify_project_ownership

project_bp = Blueprint("projects", __name__, url_prefix="/api/projects")


@project_bp.route("", methods=["GET"])
@require_auth
def list_projects():
    """List only the authenticated user's saved projects."""
    repo = current_app.extensions["repository"]
    projects = repo.list_projects(g.uid)
    return jsonify({"projects": projects}), 200


@project_bp.route("", methods=["POST"])
@require_auth
def create_project():
    """Create a new project owned by the authenticated user."""
    body = request.get_json(silent=True) or {}
    goal = str(body.get("goal", "")).strip()
    if not goal:
        return jsonify({"error": "Project goal is required."}), 400

    title = str(body.get("title") or goal[:60]).strip()
    mode = str(body.get("mode", "akyrux")).strip().lower()
    if mode not in {"akyrux", "baseline", "test_akyrux", "test_baseline"}:
        return jsonify({"error": "Invalid mode."}), 400

    test_config = body.get("testConfig")
    repo = current_app.extensions["repository"]
    project = repo.create_project(
        uid=g.uid,
        title=title,
        goal=goal,
        mode=mode,
        test_config=test_config,
    )
    repo.save_metric(
        g.uid,
        project["id"],
        {
            "eventType": "project_created",
            "mode": mode,
            "actor": g.uid,
        },
    )
    return jsonify({"project": project}), 201


@project_bp.route("/<project_id>", methods=["GET"])
@require_auth
def get_project(project_id: str):
    """Return full project state for the verified owner only."""
    repo = current_app.extensions["repository"]
    try:
        project = verify_project_ownership(repo, g.uid, project_id)
    except AuthError as exc:
        return jsonify({"error": exc.message}), exc.status_code

    return (
        jsonify(
            {
                "project": project,
                "messages": repo.list_messages(g.uid, project_id),
                "actions": repo.list_actions(g.uid, project_id),
                "files": repo.list_files(g.uid, project_id),
                "metrics": repo.list_metrics(g.uid, project_id),
            }
        ),
        200,
    )


@project_bp.route("/<project_id>", methods=["DELETE"])
@require_auth
def delete_project(project_id: str):
    """Delete a saved project owned by the authenticated user."""
    repo = current_app.extensions["repository"]
    try:
        verify_project_ownership(repo, g.uid, project_id)
    except AuthError as exc:
        return jsonify({"error": exc.message}), exc.status_code

    deleted = repo.delete_project(g.uid, project_id)
    if not deleted:
        return jsonify({"error": "Project not found."}), 404
    return jsonify({"deleted": True, "projectId": project_id}), 200
