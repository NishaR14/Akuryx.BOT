"""Guarded executors: no executor runs without passing PermissionStateMachine verification."""

from __future__ import annotations

from typing import Any, Callable

from db.repository import FirestoreRepository, utc_now_iso
from permissions.state_machine import PermissionStateMachine
from ui_adaptation.generated_site_runtime import inject_ps4_runtime


class ConfirmationRequiredError(Exception):
    """Raised when destructive/restore operations like Undo lack explicit user confirmation."""


class GuardedExecutor:
    """Executes only verified, approved/edited actions and logs every execution."""

    def __init__(
        self,
        repo: FirestoreRepository,
        gate: PermissionStateMachine,
        search_handler: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    ) -> None:
        self.repo = repo
        self.gate = gate
        self.search_handler = search_handler

    def execute_action(
        self, uid: str, project_id: str, action_id: str, approval_id: str
    ) -> dict[str, Any]:
        """Verify approval gate, run the specific action executor, mark executed, and log."""
        action, content = self.gate.verify_executable(
            uid, project_id, action_id, approval_id
        )
        action_type = action["actionType"]

        if action_type == "agent_message":
            result = self._exec_agent_message(uid, project_id, action, content)
        elif action_type == "plan":
            result = self._exec_plan(uid, project_id, action, content)
        elif action_type in {"file_create", "file_edit"}:
            result = self._exec_file_write(uid, project_id, action, content)
        elif action_type == "web_search":
            result = self._exec_web_search(uid, project_id, action, content)
        elif action_type == "preview_run":
            result = {"previewReady": True, "entryFile": content.get("entryFile", "index.html")}
        elif action_type == "export":
            files = self.repo.list_files(uid, project_id)
            result = {"exportedFiles": [f["path"] for f in files]}
        else:  # pragma: no cover - already validated by ALLOWED_ACTION_TYPES
            raise ValueError(f"Unsupported action type: {action_type}")

        now = utc_now_iso()
        action["status"] = "executed"
        action["executedAt"] = now
        action["executionResult"] = result
        action["logged"] = True
        saved = self.repo.save_action(uid, project_id, action)

        self.repo.save_metric(
            uid,
            project_id,
            {
                "eventType": "action_executed",
                "actionId": action_id,
                "approvalId": approval_id,
                "agent": action["agent"],
                "actionType": action_type,
                "userEdited": action.get("userEdited", False),
                "executedAt": now,
            },
        )
        return saved

    def _exec_agent_message(
        self, uid: str, project_id: str, action: dict[str, Any], content: dict[str, Any]
    ) -> dict[str, Any]:
        msg = self.repo.save_message(
            uid,
            project_id,
            {
                "from": content.get("from", action["agent"]),
                "to": content.get("to", "user"),
                "type": content.get("type", "answer"),
                "content": content.get("content", content),
                "reason": action.get("reason", ""),
                "confidence": action.get("confidence", 0.5),
                "depends_on": action.get("depends_on", []),
                "status": "executed",
                "approvalId": action["approvalId"],
                "sources": action.get("sources", []),
                "userEdited": action.get("userEdited", False),
            },
        )
        return {"messageId": msg["id"]}

    def _exec_plan(
        self, uid: str, project_id: str, action: dict[str, Any], content: dict[str, Any]
    ) -> dict[str, Any]:
        msg = self.repo.save_message(
            uid,
            project_id,
            {
                "from": action["agent"],
                "to": "user",
                "type": "plan",
                "content": content,
                "reason": action.get("reason", ""),
                "confidence": action.get("confidence", 0.7),
                "depends_on": action.get("depends_on", []),
                "status": "executed",
                "approvalId": action["approvalId"],
                "sources": action.get("sources", []),
                "userEdited": action.get("userEdited", False),
            },
        )
        return {"planMessageId": msg["id"]}

    def _exec_file_write(
        self, uid: str, project_id: str, action: dict[str, Any], content: dict[str, Any]
    ) -> dict[str, Any]:
        path = str(content.get("path", "")).strip()
        file_text = str(content.get("content", ""))
        if not path:
            raise ValueError("File action missing target path.")
        if path.lower().endswith((".html", ".htm")):
            file_text = inject_ps4_runtime(file_text)
        saved_file = self.repo.save_file_version(
            uid,
            project_id,
            path=path,
            content=file_text,
            metadata={
                "agent": action["agent"],
                "approvalId": action["approvalId"],
                "sources": action.get("sources", []),
                "userEdited": action.get("userEdited", False),
                "reason": action.get("reason", ""),
            },
        )
        return {"fileId": saved_file["id"], "path": path, "version": saved_file["currentVersion"]}

    def _exec_web_search(
        self, uid: str, project_id: str, action: dict[str, Any], content: dict[str, Any]
    ) -> dict[str, Any]:
        if self.search_handler is not None:
            return self.search_handler(content)
        return {
            "query": content.get("query", ""),
            "status": "unverified",
            "findings": [],
            "sources": content.get("userSources", []),
        }

    def undo_file_version(
        self,
        uid: str,
        project_id: str,
        file_id: str,
        target_version: int,
        confirmed: bool = False,
    ) -> dict[str, Any]:
        """Restore an earlier version of a file only after explicit confirmation."""
        if not confirmed:
            raise ConfirmationRequiredError(
                "Undo requires explicit user confirmation before restoring an earlier version."
            )
        target = self.repo.get_file(uid, project_id, file_id, version=target_version)
        if not target:
            raise KeyError(f"File '{file_id}' version {target_version} not found.")

        restored = self.repo.save_file_version(
            uid,
            project_id,
            path=target["path"],
            content=target["content"],
            metadata={
                "agent": "user",
                "approvalId": f"undo_v{target_version}",
                "sources": target.get("activeVersionMeta", {}).get("sources", []),
                "userEdited": True,
                "reason": f"Undo restore to version {target_version}",
            },
        )
        self.repo.save_metric(
            uid,
            project_id,
            {
                "eventType": "file_undo",
                "fileId": file_id,
                "restoredFromVersion": target_version,
                "newVersion": restored["currentVersion"],
            },
        )
        return restored
