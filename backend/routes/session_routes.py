"""Session orchestration, SSE streaming, file undo, and export endpoints."""

from __future__ import annotations

import io
import json
import queue
import zipfile
from flask import Blueprint, Response, current_app, g, jsonify, request, send_file, stream_with_context

from agents.behaviour_model import AGENT_BEHAVIOUR_MODEL
from auth.middleware import AuthError, require_auth, verify_project_ownership
from permissions.executors import ConfirmationRequiredError
from permissions.state_machine import PendingLimitError

session_bp = Blueprint("session", __name__, url_prefix="/api")


def _get_orch():
    return current_app.extensions["orchestrator"]


def _get_repo():
    return current_app.extensions["repository"]


@session_bp.route("/agents/behaviour-model", methods=["GET"])
def get_behaviour_model():
    """Return documented roles, allowed actions, states, transitions, and 4 core rules."""
    return jsonify(AGENT_BEHAVIOUR_MODEL), 200


@session_bp.route("/projects/<project_id>/start", methods=["POST"])
@require_auth
def start_project_session(project_id: str):
    repo = _get_repo()
    try:
        project = verify_project_ownership(repo, g.uid, project_id)
    except AuthError as exc:
        return jsonify({"error": exc.message}), exc.status_code

    body = request.get_json(silent=True) or {}
    user_sources = body.get("userSources") or []
    orch = _get_orch()
    try:
        result = orch.start_session(g.uid, project_id, user_sources=user_sources)
        return jsonify({"project": repo.get_project(g.uid, project_id), **result}), 200
    except PendingLimitError as exc:
        return jsonify({"error": str(exc)}), 409


@session_bp.route("/projects/<project_id>/step", methods=["POST"])
@require_auth
def step_project_session(project_id: str):
    repo = _get_repo()
    try:
        verify_project_ownership(repo, g.uid, project_id)
    except AuthError as exc:
        return jsonify({"error": exc.message}), exc.status_code

    body = request.get_json(silent=True) or {}
    agent_name = body.get("agent")
    orch = _get_orch()
    try:
        result = orch.step_agent(g.uid, project_id, agent_name=agent_name)
        return jsonify({"project": repo.get_project(g.uid, project_id), **result}), 200
    except PendingLimitError as exc:
        return jsonify({"error": str(exc)}), 409


@session_bp.route("/projects/<project_id>/retry", methods=["POST"])
@require_auth
def retry_project_step(project_id: str):
    repo = _get_repo()
    try:
        verify_project_ownership(repo, g.uid, project_id)
    except AuthError as exc:
        return jsonify({"error": exc.message}), exc.status_code

    orch = _get_orch()
    state = orch.get_runtime_state(g.uid, project_id)
    last_err = state.get("lastError") or {}
    agent = last_err.get("agent")
    state["lastError"] = None
    try:
        result = orch.step_agent(g.uid, project_id, agent_name=agent)
        return jsonify({"project": repo.get_project(g.uid, project_id), **result}), 200
    except PendingLimitError as exc:
        return jsonify({"error": str(exc)}), 409


@session_bp.route("/projects/<project_id>/pause", methods=["POST"])
@require_auth
def pause_project_session(project_id: str):
    repo = _get_repo()
    try:
        verify_project_ownership(repo, g.uid, project_id)
    except AuthError as exc:
        return jsonify({"error": exc.message}), exc.status_code

    state = _get_orch().pause_session(g.uid, project_id)
    return jsonify({"state": state}), 200


@session_bp.route("/projects/<project_id>/stop", methods=["POST"])
@require_auth
def stop_project_session(project_id: str):
    repo = _get_repo()
    try:
        verify_project_ownership(repo, g.uid, project_id)
    except AuthError as exc:
        return jsonify({"error": exc.message}), exc.status_code

    state = _get_orch().stop_session(g.uid, project_id)
    return jsonify({"state": state}), 200


@session_bp.route("/projects/<project_id>/steer", methods=["POST"])
@require_auth
def steer_project_session(project_id: str):
    repo = _get_repo()
    try:
        verify_project_ownership(repo, g.uid, project_id)
    except AuthError as exc:
        return jsonify({"error": exc.message}), exc.status_code

    body = request.get_json(silent=True) or {}
    text = str(body.get("text", "")).strip()
    if not text:
        return jsonify({"error": "Steering text is required."}), 400

    res = _get_orch().send_steering(g.uid, project_id, text)
    return jsonify(res), 200


@session_bp.route("/projects/<project_id>/sources", methods=["POST"])
@require_auth
def update_user_sources(project_id: str):
    repo = _get_repo()
    try:
        project = verify_project_ownership(repo, g.uid, project_id)
    except AuthError as exc:
        return jsonify({"error": exc.message}), exc.status_code

    body = request.get_json(silent=True) or {}
    sources = [str(s).strip() for s in (body.get("sources") or []) if str(s).strip()]
    updated = repo.update_project(g.uid, project_id, {"userSources": sources})
    return jsonify({"project": updated}), 200


@session_bp.route("/projects/<project_id>/files/<file_id>/undo", methods=["POST"])
@require_auth
def undo_file(project_id: str, file_id: str):
    repo = _get_repo()
    try:
        verify_project_ownership(repo, g.uid, project_id)
    except AuthError as exc:
        return jsonify({"error": exc.message}), exc.status_code

    body = request.get_json(silent=True) or {}
    version = body.get("version")
    confirmed = bool(body.get("confirmed", False))
    if version is None:
        return jsonify({"error": "Target version number is required."}), 400

    orch = _get_orch()
    try:
        restored = orch.executor.undo_file_version(
            g.uid, project_id, file_id, int(version), confirmed=confirmed
        )
        orch.event_bus.publish(project_id, "file_updated", {"file": restored})
        return jsonify({"file": restored}), 200
    except ConfirmationRequiredError as exc:
        return jsonify({"error": str(exc)}), 400
    except KeyError as exc:
        return jsonify({"error": str(exc)}), 404


@session_bp.route("/projects/<project_id>/export", methods=["GET"])
@require_auth
def export_project_zip(project_id: str):
    repo = _get_repo()
    try:
        project = verify_project_ownership(repo, g.uid, project_id)
    except AuthError as exc:
        return jsonify({"error": exc.message}), exc.status_code

    files = repo.list_files(g.uid, project_id)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in files:
            zf.writestr(f["path"], f.get("content", ""))
        zf.writestr(
            "akyrux-provenance.json",
            json.dumps(
                {
                    "project": project,
                    "actions": repo.list_actions(g.uid, project_id),
                    "messages": repo.list_messages(g.uid, project_id),
                },
                indent=2,
            ),
        )
    buf.seek(0)
    repo.save_metric(
        g.uid, project_id, {"eventType": "deliverable_exported", "fileCount": len(files)}
    )
    return send_file(
        buf,
        mimetype="application/zip",
        as_attachment=True,
        download_name=f"akyrux-{project_id[:8]}.zip",
    )


@session_bp.route("/projects/<project_id>/stream", methods=["GET"])
@require_auth
def stream_project_events(project_id: str):
    """Server-Sent Events stream read via fetch() so Authorization Bearer token stays in headers."""
    repo = _get_repo()
    try:
        project = verify_project_ownership(repo, g.uid, project_id)
    except AuthError as exc:
        return jsonify({"error": exc.message}), exc.status_code

    uid = g.uid
    orch = _get_orch()
    once = request.args.get("once") == "1"

    def event_stream():
        snapshot = {
            "project": repo.get_project(uid, project_id) or project,
            "runtime": orch.get_runtime_state(uid, project_id),
            "messages": repo.list_messages(uid, project_id),
            "actions": repo.list_actions(uid, project_id),
            "files": repo.list_files(uid, project_id),
            "metrics": repo.list_metrics(uid, project_id),
        }
        yield f"event: snapshot\ndata: {json.dumps(snapshot)}\n\n"
        if once:
            return

        sub_q = orch.event_bus.subscribe(project_id)
        try:
            while True:
                try:
                    evt = sub_q.get(timeout=15)
                    yield f"event: {evt['type']}\ndata: {json.dumps(evt['data'])}\n\n"
                except queue.Empty:
                    yield ": keep-alive\n\n"
        finally:
            orch.event_bus.unsubscribe(project_id, sub_q)

    return Response(
        stream_with_context(event_stream()),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
