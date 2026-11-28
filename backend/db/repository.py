"""Repository layer for users, projects, messages, actions, files (chunked), and metrics."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
import uuid


def utc_now_iso() -> str:
    """Return an ISO-8601 UTC timestamp string."""
    return datetime.now(timezone.utc).isoformat()


def chunk_text_utf8(text: str, max_bytes: int = 800_000) -> list[str]:
    """Split text into UTF-8 chunks each strictly <= max_bytes (under 1 MiB Firestore cap)."""
    encoded = text.encode("utf-8")
    if len(encoded) <= max_bytes:
        return [text]

    chunks: list[str] = []
    start = 0
    total = len(encoded)
    while start < total:
        end = min(start + max_bytes, total)
        # Back up if splitting in the middle of a multi-byte UTF-8 character
        while end > start and (encoded[end - 1] & 0xC0) == 0x80 and end < total:
            # Check if encoded[end] is a continuation byte
            if (encoded[end] & 0xC0) == 0x80:
                end -= 1
            else:
                break
        if end < total and (encoded[end] & 0xC0) == 0x80:
            while end > start and (encoded[end] & 0xC0) == 0x80:
                end -= 1
        chunks.append(encoded[start:end].decode("utf-8"))
        start = end
    return chunks


class FirestoreRepository:
    """Data access layer matching users/{uid}/projects/{projectId}/... schema."""

    def __init__(self, db: Any, chunk_bytes: int = 800_000) -> None:
        self.db = db
        self.chunk_bytes = chunk_bytes

    def _user_ref(self, uid: str) -> Any:
        return self.db.collection("users").document(uid)

    def _project_ref(self, uid: str, project_id: str) -> Any:
        return self._user_ref(uid).collection("projects").document(project_id)

    # --- Users ---

    def upsert_user_profile(
        self, uid: str, name: str, email: str
    ) -> dict[str, Any]:
        """Create or update users/{uid} profile without ever storing passwords."""
        ref = self._user_ref(uid)
        snap = ref.get()
        now = utc_now_iso()
        if snap.exists:
            existing = snap.to_dict() or {}
            profile = {
                "uid": uid,
                "name": name or existing.get("name", ""),
                "email": email or existing.get("email", ""),
                "createdAt": existing.get("createdAt", now),
                "updatedAt": now,
            }
        else:
            profile = {
                "uid": uid,
                "name": name,
                "email": email,
                "createdAt": now,
                "updatedAt": now,
            }
        ref.set(profile)
        return profile

    def get_user_profile(self, uid: str) -> dict[str, Any] | None:
        snap = self._user_ref(uid).get()
        return snap.to_dict() if snap.exists else None

    # --- Projects ---

    def create_project(
        self,
        uid: str,
        title: str,
        goal: str,
        mode: str = "akyrux",
        test_config: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        project_id = str(uuid.uuid4())
        now = utc_now_iso()
        doc = {
            "id": project_id,
            "ownerUid": uid,
            "title": title.strip() or "Untitled Project",
            "goal": goal.strip(),
            "mode": mode,
            "status": "idle",
            "roundCount": 0,
            "testConfig": test_config or None,
            "createdAt": now,
            "updatedAt": now,
        }
        self._project_ref(uid, project_id).set(doc)
        return doc

    def list_projects(self, uid: str) -> list[dict[str, Any]]:
        snaps = self._user_ref(uid).collection("projects").stream()
        items = [s.to_dict() for s in snaps if s.exists and s.to_dict()]
        items.sort(key=lambda x: x.get("updatedAt", ""), reverse=True)
        return items

    def get_project(self, uid: str, project_id: str) -> dict[str, Any] | None:
        snap = self._project_ref(uid, project_id).get()
        return snap.to_dict() if snap.exists else None

    def update_project(
        self, uid: str, project_id: str, fields: dict[str, Any]
    ) -> dict[str, Any] | None:
        ref = self._project_ref(uid, project_id)
        snap = ref.get()
        if not snap.exists:
            return None
        payload = dict(fields)
        payload["updatedAt"] = utc_now_iso()
        ref.update(payload)
        return ref.get().to_dict()

    def project_exists_for_any_user(self, project_id: str) -> bool:
        """Used to distinguish 403 Forbidden (other user's project) from 404 Not Found."""
        for snap in self.db.collection_group("projects").stream():
            if snap.id == project_id:
                return True
        return False

    def delete_project(self, uid: str, project_id: str) -> bool:
        """Delete a project and all its subcollections (messages, actions, files/chunks, metrics)."""
        proj_ref = self._project_ref(uid, project_id)
        if not proj_ref.get().exists:
            return False

        for file_snap in proj_ref.collection("files").stream():
            file_ref = proj_ref.collection("files").document(file_snap.id)
            for chunk_snap in file_ref.collection("chunks").stream():
                file_ref.collection("chunks").document(chunk_snap.id).delete()
            file_ref.delete()

        for subcol in ("messages", "actions", "metrics"):
            for snap in proj_ref.collection(subcol).stream():
                proj_ref.collection(subcol).document(snap.id).delete()

        proj_ref.delete()
        return True

    # --- Subcollections: messages, actions, metrics ---

    def save_message(
        self, uid: str, project_id: str, message: dict[str, Any]
    ) -> dict[str, Any]:
        msg = dict(message)
        msg.setdefault("id", str(uuid.uuid4()))
        msg.setdefault("createdAt", utc_now_iso())
        self._project_ref(uid, project_id).collection("messages").document(
            msg["id"]
        ).set(msg)
        return msg

    def list_messages(self, uid: str, project_id: str) -> list[dict[str, Any]]:
        snaps = self._project_ref(uid, project_id).collection("messages").stream()
        items = [s.to_dict() for s in snaps if s.exists and s.to_dict()]
        items.sort(key=lambda x: x.get("createdAt", ""))
        return items

    def save_action(
        self, uid: str, project_id: str, action: dict[str, Any]
    ) -> dict[str, Any]:
        act = dict(action)
        act.setdefault("id", str(uuid.uuid4()))
        act.setdefault("createdAt", utc_now_iso())
        act["updatedAt"] = utc_now_iso()
        self._project_ref(uid, project_id).collection("actions").document(
            act["id"]
        ).set(act)
        return act

    def get_action(
        self, uid: str, project_id: str, action_id: str
    ) -> dict[str, Any] | None:
        snap = (
            self._project_ref(uid, project_id)
            .collection("actions")
            .document(action_id)
            .get()
        )
        return snap.to_dict() if snap.exists else None

    def list_actions(self, uid: str, project_id: str) -> list[dict[str, Any]]:
        snaps = self._project_ref(uid, project_id).collection("actions").stream()
        items = [s.to_dict() for s in snaps if s.exists and s.to_dict()]
        items.sort(key=lambda x: x.get("createdAt", ""))
        return items

    def save_metric(
        self, uid: str, project_id: str, metric: dict[str, Any]
    ) -> dict[str, Any]:
        entry = dict(metric)
        entry.setdefault("id", str(uuid.uuid4()))
        entry.setdefault("timestamp", utc_now_iso())
        self._project_ref(uid, project_id).collection("metrics").document(
            entry["id"]
        ).set(entry)
        return entry

    def list_metrics(self, uid: str, project_id: str) -> list[dict[str, Any]]:
        snaps = self._project_ref(uid, project_id).collection("metrics").stream()
        items = [s.to_dict() for s in snaps if s.exists and s.to_dict()]
        items.sort(key=lambda x: x.get("timestamp", ""))
        return items

    # --- Chunked Versioned Files (under 1 MiB Firestore limit) ---

    def save_file_version(
        self,
        uid: str,
        project_id: str,
        path: str,
        content: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        file_id = path.replace("/", "__").replace(" ", "_")
        file_ref = self._project_ref(uid, project_id).collection("files").document(
            file_id
        )
        existing_snap = file_ref.get()
        existing = existing_snap.to_dict() if existing_snap.exists else None
        versions = list(existing.get("versions", [])) if existing else []
        version_num = len(versions) + 1
        now = utc_now_iso()

        chunks = chunk_text_utf8(content, self.chunk_bytes)
        chunk_ids: list[str] = []
        for idx, chunk_str in enumerate(chunks):
            chunk_id = f"v{version_num}_c{idx}"
            chunk_ids.append(chunk_id)
            file_ref.collection("chunks").document(chunk_id).set(
                {
                    "version": version_num,
                    "index": idx,
                    "text": chunk_str,
                    "createdAt": now,
                }
            )

        version_entry = {
            "version": version_num,
            "chunkIds": chunk_ids,
            "byteLength": len(content.encode("utf-8")),
            "createdAt": now,
            "agent": (metadata or {}).get("agent", "developer"),
            "approvalId": (metadata or {}).get("approvalId", ""),
            "sources": (metadata or {}).get("sources", []),
            "userEdited": (metadata or {}).get("userEdited", False),
            "reason": (metadata or {}).get("reason", ""),
        }
        versions.append(version_entry)

        file_doc = {
            "id": file_id,
            "path": path,
            "currentVersion": version_num,
            "versions": versions,
            "updatedAt": now,
            "createdAt": existing.get("createdAt", now) if existing else now,
        }
        file_ref.set(file_doc)
        return {**file_doc, "content": content}

    def get_file(
        self, uid: str, project_id: str, file_id: str, version: int | None = None
    ) -> dict[str, Any] | None:
        file_ref = self._project_ref(uid, project_id).collection("files").document(
            file_id
        )
        snap = file_ref.get()
        if not snap.exists:
            return None
        doc = snap.to_dict() or {}
        target_version = version if version is not None else doc.get("currentVersion", 1)
        version_meta = next(
            (v for v in doc.get("versions", []) if v["version"] == target_version),
            None,
        )
        if not version_meta:
            return None

        parts: list[str] = []
        for chunk_id in version_meta.get("chunkIds", []):
            c_snap = file_ref.collection("chunks").document(chunk_id).get()
            if c_snap.exists:
                parts.append((c_snap.to_dict() or {}).get("text", ""))
        return {**doc, "content": "".join(parts), "activeVersionMeta": version_meta}

    def list_files(self, uid: str, project_id: str) -> list[dict[str, Any]]:
        snaps = self._project_ref(uid, project_id).collection("files").stream()
        result: list[dict[str, Any]] = []
        for s in snaps:
            if s.exists:
                loaded = self.get_file(uid, project_id, s.id)
                if loaded:
                    result.append(loaded)
        result.sort(key=lambda x: x.get("path", ""))
        return result
