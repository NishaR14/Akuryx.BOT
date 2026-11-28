"""Admin script to export all participants' raw Firestore logs to CSV (and blinded deliverables)."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from config import get_config
from db.firestore_client import init_firestore
from db.repository import FirestoreRepository


def export_all_to_csv(db: Any, out_dir: Path) -> dict[str, Path]:
    """Export per-project summary CSV, raw metrics CSV, and blinded deliverables JSON."""
    out_dir.mkdir(parents=True, exist_ok=True)
    repo = FirestoreRepository(db)

    summary_rows: list[dict[str, Any]] = []
    raw_metric_rows: list[dict[str, Any]] = []
    blinded_outputs: list[dict[str, Any]] = []

    for user_snap in db.collection("users").stream():
        uid = user_snap.id
        for proj in repo.list_projects(uid):
            pid = proj["id"]
            metrics = repo.list_metrics(uid, pid)
            actions = repo.list_actions(uid, pid)
            files = repo.list_files(uid, pid)
            rating = next(
                (m for m in reversed(metrics) if m.get("eventType") == "post_task_rating"),
                {},
            )
            test_cfg = proj.get("testConfig") or {}
            participant_code = (
                rating.get("participantCode")
                or test_cfg.get("participantCode")
                or f"ANON_{uid[:6]}"
            )
            caught_ids = sorted(
                {
                    m.get("errorId")
                    for m in metrics
                    if m.get("eventType") == "planted_error_caught" and m.get("errorId")
                }
            )
            wrongly_rejected = sum(
                1
                for m in metrics
                if m.get("eventType")
                in {"correct_action_wrongly_rejected", "correct_content_wrongly_changed"}
            )
            total_tokens = sum(
                int(m.get("totalTokens", 0))
                for m in metrics
                if m.get("eventType") == "token_usage"
            )
            api_errors = sum(
                1 for m in metrics if m.get("eventType") == "api_or_validation_error"
            )

            summary_rows.append(
                {
                    "participant_code": participant_code,
                    "project_id": pid,
                    "mode": proj.get("mode", "akyrux"),
                    "task_id": test_cfg.get("taskId", ""),
                    "status": proj.get("status", ""),
                    "round_count": proj.get("roundCount", 0),
                    "actions_proposed": sum(1 for a in actions if a.get("status") != "cancelled"),
                    "actions_approved": sum(1 for a in actions if a.get("status") == "executed" and not a.get("userEdited")),
                    "actions_edited": sum(1 for a in actions if a.get("userEdited")),
                    "actions_rejected": sum(1 for a in actions if a.get("status") == "rejected"),
                    "planted_errors_caught_count": len(caught_ids),
                    "planted_errors_caught_pct": round((len(caught_ids) / 3.0) * 100.0, 2)
                    if test_cfg.get("taskId")
                    else "",
                    "over_correction_count": wrongly_rejected,
                    "total_tokens": total_tokens,
                    "api_error_count": api_errors,
                    "trust_1_7": rating.get("trust", ""),
                    "perceived_control_1_7": rating.get("perceivedControl", ""),
                    "nasa_tlx_0_100": rating.get("nasaTlx", ""),
                    "checklist_score_pct": rating.get("checklistScorePct", ""),
                    "created_at": proj.get("createdAt", ""),
                    "updated_at": proj.get("updatedAt", ""),
                }
            )

            for m in metrics:
                raw_metric_rows.append(
                    {
                        "participant_code": participant_code,
                        "project_id": pid,
                        "mode": proj.get("mode", ""),
                        "event_type": m.get("eventType", ""),
                        "timestamp": m.get("timestamp", ""),
                        "payload_json": json.dumps(m, ensure_ascii=False),
                    }
                )

            # Blinded deliverable export (strips mode label for independent rater scoring)
            blinded_outputs.append(
                {
                    "blind_id": f"{participant_code}_{pid[:8]}",
                    "task_id": test_cfg.get("taskId", ""),
                    "files": [{"path": f["path"], "content": f.get("content", "")} for f in files],
                }
            )

    summary_path = out_dir / "study_sessions_summary.csv"
    raw_path = out_dir / "study_raw_events.csv"
    blinded_path = out_dir / "blinded_deliverables.json"

    summary_fields = list(summary_rows[0].keys()) if summary_rows else [
        "participant_code", "project_id", "mode", "task_id", "status", "round_count",
        "actions_proposed", "actions_approved", "actions_edited", "actions_rejected",
        "planted_errors_caught_count", "planted_errors_caught_pct", "over_correction_count",
        "total_tokens", "api_error_count", "trust_1_7", "perceived_control_1_7",
        "nasa_tlx_0_100", "checklist_score_pct", "created_at", "updated_at",
    ]
    with open(summary_path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=summary_fields)
        writer.writeheader()
        writer.writerows(summary_rows)

    raw_fields = [
        "participant_code", "project_id", "mode", "event_type", "timestamp", "payload_json"
    ]
    with open(raw_path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=raw_fields)
        writer.writeheader()
        writer.writerows(raw_metric_rows)

    with open(blinded_path, "w", encoding="utf-8") as fh:
        json.dump(blinded_outputs, fh, indent=2, ensure_ascii=False)

    return {
        "summary_csv": summary_path,
        "raw_csv": raw_path,
        "blinded_json": blinded_path,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Export Akyrux.BoT Firestore study logs to CSV.")
    parser.add_argument("--out", default=str(ROOT_DIR / "study_exports"), help="Output directory")
    args = parser.parse_args()

    cfg = get_config()
    db = init_firestore(cfg)
    paths = export_all_to_csv(db, Path(args.out))
    print("Export complete:")
    for key, p in paths.items():
        print(f"  {key}: {p}")


if __name__ == "__main__":
    main()
