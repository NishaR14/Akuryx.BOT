"""Firebase ID token verification and ownership enforcement middleware."""

from __future__ import annotations

from functools import wraps
from typing import Any, Callable
from flask import current_app, g, jsonify, request


class AuthError(Exception):
    """Raised when Firebase ID token verification fails."""

    def __init__(self, message: str, status_code: int = 401) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def default_token_verifier(id_token: str) -> dict[str, Any]:
    """Verify a Firebase ID token using firebase_admin.auth."""
    from firebase_admin import auth as fb_auth

    return fb_auth.verify_id_token(id_token, check_revoked=False)


def extract_bearer_token() -> str:
    """Extract Bearer token from Authorization header."""
    header = request.headers.get("Authorization", "")
    if not header or not header.startswith("Bearer "):
        raise AuthError("Missing or invalid Authorization Bearer token.", 401)
    token = header[len("Bearer ") :].strip()
    if not token:
        raise AuthError("Empty Bearer token.", 401)
    return token


def require_auth(fn: Callable) -> Callable:
    """Flask route decorator requiring a valid Firebase ID token."""

    @wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            token = extract_bearer_token()
            verifier = current_app.extensions.get(
                "token_verifier", default_token_verifier
            )
            decoded = verifier(token)
        except AuthError as exc:
            return jsonify({"error": exc.message}), exc.status_code
        except Exception as exc:  # pragma: no cover - defensive firebase-admin catch
            return jsonify({"error": f"Invalid or expired token: {exc}"}), 401

        uid = decoded.get("uid") or decoded.get("user_id") or decoded.get("sub")
        if not uid:
            return jsonify({"error": "Token missing uid claim."}), 401

        g.uid = uid
        g.user_email = decoded.get("email", "")
        g.user_name = decoded.get("name", "")
        g.token_claims = decoded
        return fn(*args, **kwargs)

    return wrapper


def verify_project_ownership(repo: Any, uid: str, project_id: str) -> dict[str, Any]:
    """Ensure the authenticated user owns the requested project."""
    project = repo.get_project(uid, project_id)
    if project is not None:
        if project.get("ownerUid") and project["ownerUid"] != uid:
            raise AuthError("Forbidden: you do not own this project.", 403)
        return project

    # Check if the project exists under another user's collection so we return 403 vs 404 accurately
    if hasattr(repo, "project_exists_for_any_user") and repo.project_exists_for_any_user(
        project_id
    ):
        raise AuthError("Forbidden: you do not own this project.", 403)

    raise AuthError("Project not found.", 404)
