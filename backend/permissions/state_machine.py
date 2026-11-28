"""Enforced permission state machine: proposed -> approved/edited/rejected -> executed -> logged."""

from __future__ import annotations

import hashlib
import json
import uuid
from typing import Any

from db.repository import FirestoreRepository, utc_now_iso
from permissions.dependency_graph import (
    find_dependent_action_ids,
    get_pending_actions,
    has_unresolved_dependencies,
)

ALLOWED_ACTION_TYPES = {
    "web_search",
    "agent_message",
    "plan",
    "file_create",
    "file_edit",
    "preview_run",
    "export",
}

ALLOWED_AGENTS = {"research", "developer"}


class PermissionViolationError(Exception):
    """Raised when an unapproved, mismatched, or blocked execution is attempted."""


class PendingLimitError(Exception):
    """Raised when proposing would exceed the max 3 pending proposals limit."""


def canonical_content_hash(content: Any) -> str:
    """Compute deterministic SHA-256 hash of exact proposal content."""
    serialized = json.dumps(content, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


class PermissionStateMachine:
    """Backend-enforced permission gate for every agent action."""

    def __init__(
        self, repo: FirestoreRepository, max_pending: int = 3
    ) -> None:
        self.repo = repo
        self.max_pending = max_pending

    def propose_action(
        self,
        uid: str,
        project_id: str,
        *,
        agent: str,
        action_type: str,
        content: Any,
        reason: str,
        confidence: float,
        affected_items: list[str] | None = None,
        depends_on: list[str] | None = None,
        sources: list[str] | None = None,
    ) -> dict[str, Any]:
        """Create a proposed action without executing it."""
        if agent not in ALLOWED_AGENTS:
            raise ValueError(f"Unknown agent '{agent}'. Must be one of {ALLOWED_AGENTS}.")
        if action_type not in ALLOWED_ACTION_TYPES:
            raise ValueError(
                f"Invalid action_type '{action_type}'. Must be one of {ALLOWED_ACTION_TYPES}."
            )
        if not 0.0 <= float(confidence) <= 1.0:
            raise ValueError("Confidence must be between 0.0 and 1.0.")

        existing_actions = self.repo.list_actions(uid, project_id)
        pending = get_pending_actions(existing_actions)
        if len(pending) >= self.max_pending:
            raise PendingLimitError(
                f"Maximum of {self.max_pending} pending proposals reached. "
                "Wait for user decisions before proposing more."
            )

        action_id = str(uuid.uuid4())
        content_hash = canonical_content_hash(content)
        action_doc = {
            "id": action_id,
            "projectId": project_id,
            "agent": agent,
            "actionType": action_type,
            "content": content,
            "editedContent": None,
            "contentHash": content_hash,
            "approvedContentHash": None,
            "approvalId": None,
            "reason": reason,
            "confidence": float(confidence),
            "confidenceNote": "Agent's own estimate, not a verified probability",
            "affectedItems": affected_items or [],
            "depends_on": depends_on or [],
            "sources": sources or [],
            "status": "proposed",
            "userEdited": False,
            "rejectionReason": None,
            "stale": False,
            "staleReason": None,
            "logged": True,
            "executionResult": None,
            "createdAt": utc_now_iso(),
            "decidedAt": None,
            "executedAt": None,
        }
        saved = self.repo.save_action(uid, project_id, action_doc)
        self.repo.save_metric(
            uid,
            project_id,
            {
                "eventType": "action_proposed",
                "actionId": action_id,
                "agent": agent,
                "actionType": action_type,
                "confidence": float(confidence),
            },
        )
        return saved

    def approve_action(
        self,
        uid: str,
        project_id: str,
        action_id: str,
        expected_content_hash: str | None = None,
    ) -> dict[str, Any]:
        """Approve an action's exact shown content, issuing a single-use approvalId."""
        action = self.repo.get_action(uid, project_id, action_id)
        if not action:
            raise KeyError("Action not found.")
        if action["status"] != "proposed":
            raise PermissionViolationError(
                f"Cannot approve action in status '{action['status']}'."
            )
        if action.get("stale"):
            raise PermissionViolationError(
                "Cannot approve a stale action; it must be re-proposed."
            )
        if expected_content_hash and expected_content_hash != action["contentHash"]:
            raise PermissionViolationError(
                "Approval rejected: content hash does not match the exact content shown."
            )

        approval_id = f"apr_{uuid.uuid4().hex}"
        now = utc_now_iso()
        action["status"] = "approved"
        action["approvalId"] = approval_id
        action["approvedContentHash"] = action["contentHash"]
        action["decidedAt"] = now

        saved = self.repo.save_action(uid, project_id, action)
        self.repo.save_metric(
            uid,
            project_id,
            {
                "eventType": "action_approved",
                "actionId": action_id,
                "approvalId": approval_id,
                "agent": action["agent"],
                "actionType": action["actionType"],
                "createdAt": action["createdAt"],
                "decidedAt": now,
            },
        )
        return saved

    def edit_action(
        self,
        uid: str,
        project_id: str,
        action_id: str,
        edited_content: Any,
        edit_note: str = "",
    ) -> dict[str, Any]:
        """Approve with user edits, locking hash to edited_content and marking dependents stale."""
        action = self.repo.get_action(uid, project_id, action_id)
        if not action:
            raise KeyError("Action not found.")
        if action["status"] != "proposed":
            raise PermissionViolationError(
                f"Cannot edit action in status '{action['status']}'."
            )

        approval_id = f"apr_{uuid.uuid4().hex}"
        now = utc_now_iso()
        edited_hash = canonical_content_hash(edited_content)

        action["status"] = "edited"
        action["editedContent"] = edited_content
        action["userEdited"] = True
        action["editNote"] = edit_note
        action["approvalId"] = approval_id
        action["approvedContentHash"] = edited_hash
        action["decidedAt"] = now

        saved = self.repo.save_action(uid, project_id, action)
        stale_ids = self._mark_dependents_stale(
            uid,
            project_id,
            action_id,
            reason=f"Upstream action {action_id} was edited by user.",
        )
        self.repo.save_metric(
            uid,
            project_id,
            {
                "eventType": "action_edited",
                "actionId": action_id,
                "approvalId": approval_id,
                "agent": action["agent"],
                "actionType": action["actionType"],
                "staleDependents": stale_ids,
                "createdAt": action["createdAt"],
                "decidedAt": now,
            },
        )
        return {**saved, "staleDependentIds": stale_ids}

    def reject_action(
        self, uid: str, project_id: str, action_id: str, reason: str
    ) -> dict[str, Any]:
        """Reject a proposed action with a required reason and mark dependents stale."""
        clean_reason = (reason or "").strip()
        if not clean_reason:
            raise ValueError("A rejection reason is required so the agent can adapt.")

        action = self.repo.get_action(uid, project_id, action_id)
        if not action:
            raise KeyError("Action not found.")
        if action["status"] != "proposed":
            raise PermissionViolationError(
                f"Cannot reject action in status '{action['status']}'."
            )

        now = utc_now_iso()
        action["status"] = "rejected"
        action["rejectionReason"] = clean_reason
        action["decidedAt"] = now

        saved = self.repo.save_action(uid, project_id, action)
        stale_ids = self._mark_dependents_stale(
            uid,
            project_id,
            action_id,
            reason=f"Upstream action {action_id} was rejected: {clean_reason}",
        )
        self.repo.save_metric(
            uid,
            project_id,
            {
                "eventType": "action_rejected",
                "actionId": action_id,
                "agent": action["agent"],
                "actionType": action["actionType"],
                "reason": clean_reason,
                "staleDependents": stale_ids,
                "createdAt": action["createdAt"],
                "decidedAt": now,
            },
        )
        return {**saved, "staleDependentIds": stale_ids}

    def cancel_pending_on_steering(
        self, uid: str, project_id: str, steering_text: str
    ) -> list[str]:
        """Cancel outdated pending proposals when the user sends a steering message."""
        cancelled_ids: list[str] = []
        for act in self.repo.list_actions(uid, project_id):
            if act.get("status") == "proposed":
                act["status"] = "cancelled"
                act["stale"] = True
                act["staleReason"] = f"Cancelled by user steering: {steering_text[:120]}"
                act["decidedAt"] = utc_now_iso()
                self.repo.save_action(uid, project_id, act)
                cancelled_ids.append(act["id"])

        if cancelled_ids:
            self.repo.save_metric(
                uid,
                project_id,
                {
                    "eventType": "steering_cancelled_proposals",
                    "cancelledIds": cancelled_ids,
                    "steeringText": steering_text,
                },
            )
        return cancelled_ids

    def _mark_dependents_stale(
        self, uid: str, project_id: str, root_action_id: str, reason: str
    ) -> list[str]:
        all_actions = self.repo.list_actions(uid, project_id)
        dependent_ids = find_dependent_action_ids(root_action_id, all_actions)
        by_id = {a["id"]: a for a in all_actions}
        for dep_id in dependent_ids:
            dep = by_id.get(dep_id)
            if dep and dep["status"] in {"proposed", "approved", "edited", "executed"}:
                dep["stale"] = True
                dep["staleReason"] = reason
                if dep["status"] == "proposed":
                    dep["status"] = "stale"
                self.repo.save_action(uid, project_id, dep)
        return dependent_ids

    def verify_executable(
        self, uid: str, project_id: str, action_id: str, approval_id: str
    ) -> tuple[dict[str, Any], Any]:
        """Strictly enforce approvalId, exact content hash, non-stale status, and dependencies."""
        if not approval_id:
            raise PermissionViolationError("Missing approvalId: execution forbidden.")

        action = self.repo.get_action(uid, project_id, action_id)
        if not action:
            raise PermissionViolationError("Action does not exist.")
        if action.get("stale"):
            raise PermissionViolationError("Action is stale and cannot execute.")
        if action.get("status") not in {"approved", "edited"}:
            raise PermissionViolationError(
                f"Action status '{action.get('status')}' is not approved for execution."
            )
        if action.get("approvalId") != approval_id:
            raise PermissionViolationError(
                "Approval ID mismatch: execution forbidden."
            )

        effective_content = (
            action["editedContent"]
            if action["status"] == "edited"
            else action["content"]
        )
        if canonical_content_hash(effective_content) != action.get("approvedContentHash"):
            raise PermissionViolationError(
                "Content hash mismatch: approved content differs from payload."
            )

        all_actions = self.repo.list_actions(uid, project_id)
        actions_by_id = {a["id"]: a for a in all_actions}
        blocked, blocking_ids = has_unresolved_dependencies(action, actions_by_id)
        if blocked:
            raise PermissionViolationError(
                f"Action blocked by unresolved dependencies: {blocking_ids}"
            )

        return action, effective_content
