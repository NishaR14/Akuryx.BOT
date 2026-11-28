"""Firebase Admin initialization and Firestore client abstraction."""

from __future__ import annotations

import copy
import json
import threading
from pathlib import Path
from typing import Any

from config import AppConfig


class InMemoryDocumentSnapshot:
    """Minimal Firestore DocumentSnapshot mirror for unit/integration tests."""

    def __init__(self, doc_id: str, data: dict[str, Any] | None, exists: bool) -> None:
        self.id = doc_id
        self._data = copy.deepcopy(data) if data is not None else None
        self.exists = exists

    def to_dict(self) -> dict[str, Any] | None:
        return copy.deepcopy(self._data) if self._data is not None else None


class InMemoryDocumentRef:
    """Minimal Firestore DocumentReference mirror supporting subcollections."""

    def __init__(self, store: dict[str, Any], path: str) -> None:
        self._store = store
        self.path = path
        self.id = path.split("/")[-1]

    def collection(self, name: str) -> "InMemoryCollectionRef":
        return InMemoryCollectionRef(self._store, f"{self.path}/{name}")

    def set(self, data: dict[str, Any], merge: bool = False) -> None:
        if merge and self.path in self._store["docs"]:
            existing = copy.deepcopy(self._store["docs"][self.path])
            existing.update(copy.deepcopy(data))
            self._store["docs"][self.path] = existing
        else:
            self._store["docs"][self.path] = copy.deepcopy(data)

    def update(self, data: dict[str, Any]) -> None:
        if self.path not in self._store["docs"]:
            raise KeyError(f"Document {self.path} does not exist")
        self._store["docs"][self.path].update(copy.deepcopy(data))

    def get(self) -> InMemoryDocumentSnapshot:
        if self.path in self._store["docs"]:
            return InMemoryDocumentSnapshot(
                self.id, self._store["docs"][self.path], True
            )
        return InMemoryDocumentSnapshot(self.id, None, False)

    def delete(self) -> None:
        self._store["docs"].pop(self.path, None)


class InMemoryCollectionRef:
    """Minimal Firestore CollectionReference mirror."""

    def __init__(self, store: dict[str, Any], path: str) -> None:
        self._store = store
        self.path = path

    def document(self, doc_id: str) -> InMemoryDocumentRef:
        return InMemoryDocumentRef(self._store, f"{self.path}/{doc_id}")

    def stream(self) -> list[InMemoryDocumentSnapshot]:
        prefix = f"{self.path}/"
        results: list[InMemoryDocumentSnapshot] = []
        for full_path, data in self._store["docs"].items():
            if not full_path.startswith(prefix):
                continue
            remainder = full_path[len(prefix) :]
            if "/" not in remainder:
                results.append(InMemoryDocumentSnapshot(remainder, data, True))
        return results


class InMemoryCollectionGroupRef:
    """Minimal Firestore CollectionGroup mirror."""

    def __init__(self, store: dict[str, Any], name: str) -> None:
        self._store = store
        self.name = name

    def stream(self) -> list[InMemoryDocumentSnapshot]:
        results: list[InMemoryDocumentSnapshot] = []
        for full_path, data in self._store["docs"].items():
            parts = full_path.split("/")
            if len(parts) >= 2 and parts[-2] == self.name:
                results.append(InMemoryDocumentSnapshot(parts[-1], data, True))
        return results


class InMemoryFirestoreClient:
    """Thread-safe-enough in-memory Firestore double for local testing."""

    def __init__(self) -> None:
        self._store: dict[str, Any] = {"docs": {}}

    def collection(self, name: str) -> InMemoryCollectionRef:
        return InMemoryCollectionRef(self._store, name)

    def collection_group(self, name: str) -> InMemoryCollectionGroupRef:
        return InMemoryCollectionGroupRef(self._store, name)

    def all_paths(self) -> list[str]:
        return list(self._store["docs"].keys())


class LocalJsonFirestoreClient(InMemoryFirestoreClient):
    """Persistent local JSON-backed Firestore mirror used when Spark-plan quota is exceeded."""

    def __init__(self, json_path: Path) -> None:
        super().__init__()
        self._path = json_path
        self._lock = threading.Lock()
        self._path.parent.mkdir(parents=True, exist_ok=True)
        if self._path.exists():
            try:
                loaded = json.loads(self._path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict) and "docs" in loaded:
                    self._store = loaded
            except Exception:
                pass

    def _flush(self) -> None:
        with self._lock:
            self._path.write_text(
                json.dumps(self._store, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )

    def collection(self, name: str) -> "LocalJsonCollectionRef":
        return LocalJsonCollectionRef(self._store, name, self._flush)


class LocalJsonDocumentRef(InMemoryDocumentRef):
    def __init__(self, store: dict[str, Any], path: str, flush_fn: Any) -> None:
        super().__init__(store, path)
        self._flush = flush_fn

    def collection(self, name: str) -> "LocalJsonCollectionRef":
        return LocalJsonCollectionRef(self._store, f"{self.path}/{name}", self._flush)

    def set(self, data: dict[str, Any], merge: bool = False) -> None:
        super().set(data, merge=merge)
        self._flush()

    def update(self, data: dict[str, Any]) -> None:
        super().update(data)
        self._flush()

    def delete(self) -> None:
        super().delete()
        self._flush()


class LocalJsonCollectionRef(InMemoryCollectionRef):
    def __init__(self, store: dict[str, Any], path: str, flush_fn: Any) -> None:
        super().__init__(store, path)
        self._flush = flush_fn

    def document(self, doc_id: str) -> LocalJsonDocumentRef:
        return LocalJsonDocumentRef(self._store, f"{self.path}/{doc_id}", self._flush)


def init_firestore(config: AppConfig) -> Any:
    """Initialize real Firestore via firebase_admin, or InMemoryFirestoreClient in test mode."""
    if config.testing:
        return InMemoryFirestoreClient()

    if not config.firebase_service_account_path:
        raise RuntimeError(
            "FIREBASE_SERVICE_ACCOUNT_PATH is not configured. See README.md for setup."
        )

    sa_path = Path(config.firebase_service_account_path)
    if not sa_path.is_absolute():
        sa_path = Path(__file__).resolve().parent.parent.parent / sa_path
    if not sa_path.exists():
        raise RuntimeError(
            f"Firebase service account file not found at {sa_path}. See README.md for setup."
        )

    import firebase_admin
    from firebase_admin import credentials, firestore

    if not firebase_admin._apps:
        cred = credentials.Certificate(str(sa_path))
        options = (
            {"projectId": config.firebase_project_id}
            if config.firebase_project_id
            else None
        )
        firebase_admin.initialize_app(cred, options)

    client = firestore.client()
    # In development, probe 1 lightweight read; if Spark-plan daily quota is exhausted (429),
    # fall back to local JSON persistence so the user can keep working without interruption.
    if config.flask_env == "development":
        try:
            list(client.collection("users").limit(1).stream())
        except Exception as exc:
            if "429" in str(exc) or "Quota exceeded" in str(exc) or "ResourceExhausted" in type(exc).__name__:
                local_path = Path(__file__).resolve().parent.parent / "data" / "local_store.json"
                print(f"[WARN] Firestore quota exceeded (429); falling back to local store: {local_path}")
                return LocalJsonFirestoreClient(local_path)
    return client
