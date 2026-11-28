"""Authentication and profile endpoints."""

from __future__ import annotations

from flask import Blueprint, current_app, g, jsonify, request
from auth.middleware import require_auth

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")


@auth_bp.route("/profile", methods=["GET"])
@require_auth
def get_profile():
    """Return the authenticated user's profile from Firestore."""
    repo = current_app.extensions["repository"]
    profile = repo.get_user_profile(g.uid)
    if profile is None:
        profile = repo.upsert_user_profile(g.uid, g.user_name, g.user_email)
    return jsonify({"profile": profile}), 200


@auth_bp.route("/profile", methods=["PUT", "POST"])
@require_auth
def sync_profile():
    """Create or update the authenticated user's profile (never storing password)."""
    body = request.get_json(silent=True) or {}
    if "password" in body or "passwordHash" in body:
        return jsonify({"error": "Passwords must never be stored in Firestore."}), 400

    name = str(body.get("name") or g.user_name or "").strip()
    email = str(body.get("email") or g.user_email or "").strip()
    if not name:
        return jsonify({"error": "Name is required."}), 400

    repo = current_app.extensions["repository"]
    profile = repo.upsert_user_profile(g.uid, name, email)
    return jsonify({"profile": profile}), 200
