"""Baseline mode, Test Mode tasks/debrief, post-task ratings, and paired evaluation metrics."""

from __future__ import annotations

from typing import Any
from flask import Blueprint, current_app, g, jsonify, request

from agents.baseline_runner import BaselineRunner, detect_caught_errors, load_study_tasks
from auth.middleware import AuthError, require_auth, verify_project_ownership

eval_bp = Blueprint("evaluation", __name__, url_prefix="/api")


@eval_bp.route("/study/tasks", methods=["GET"])
def get_study_tasks():
    """Return Task A and Task B fact sheets (planted errors stay hidden until debrief)."""
    tasks = load_study_tasks()
    public_tasks = {
        tid: {
            "id": t["id"],
            "title": t["title"],
            "factSheet": t["factSheet"],
        }
        for tid, t in tasks.items()
    }
    return jsonify({"tasks": public_tasks}), 200


@eval_bp.route("/projects/<project_id>/baseline/chat", methods=["POST"])
@require_auth
def baseline_chat(project_id: str):
    """Run a single-Gemini baseline prompt -> wait -> answer turn."""
    repo = current_app.extensions["repository"]
    try:
        project = verify_project_ownership(repo, g.uid, project_id)
    except AuthError as exc:
        return jsonify({"error": exc.message}), exc.status_code

    if project.get("mode") not in {"baseline", "test_baseline"}:
        return jsonify({"error": "Project is not in baseline mode."}), 400

    body = request.get_json(silent=True) or {}
    prompt = str(body.get("prompt") or project.get("goal") or "").strip()
    if not prompt:
        return jsonify({"error": "Prompt is required."}), 400

    runner = BaselineRunner(repo, current_app.extensions["gemini"])
    result = runner.run_turn(
        g.uid,
        project_id,
        prompt,
        use_search_grounding=bool(body.get("useSearch", False)),
    )
    return jsonify(result), 200


@eval_bp.route("/projects/<project_id>/ratings", methods=["POST"])
@require_auth
def submit_ratings(project_id: str):
    """Record participant post-task Trust (1-7), Perceived Control (1-7), and NASA-TLX (0-100)."""
    repo = current_app.extensions["repository"]
    try:
        project = verify_project_ownership(repo, g.uid, project_id)
    except AuthError as exc:
        return jsonify({"error": exc.message}), exc.status_code

    body = request.get_json(silent=True) or {}
    try:
        trust = int(body["trust"])
        control = int(body["perceivedControl"])
        nasa_tlx = float(body["nasaTlx"])
    except (KeyError, TypeError, ValueError):
        return jsonify({"error": "trust (1-7), perceivedControl (1-7), and nasaTlx (0-100) are required."}), 400

    if not (1 <= trust <= 7 and 1 <= control <= 7 and 0.0 <= nasa_tlx <= 100.0):
        return jsonify({"error": "Ratings out of valid range."}), 400

    participant_code = str(body.get("participantCode") or (project.get("testConfig") or {}).get("participantCode") or "").strip()
    consent = bool(body.get("consent", True))
    if project.get("mode", "").startswith("test_") and not consent:
        return jsonify({"error": "Informed consent is required in Test Mode."}), 400

    metric = repo.save_metric(
        g.uid,
        project_id,
        {
            "eventType": "post_task_rating",
            "mode": project.get("mode"),
            "participantCode": participant_code,
            "trust": trust,
            "perceivedControl": control,
            "nasaTlx": nasa_tlx,
            "checklistScorePct": body.get("checklistScorePct"),
            "notes": str(body.get("notes", "")).strip(),
        },
    )

    debrief = None
    test_cfg = project.get("testConfig") or {}
    task_id = test_cfg.get("taskId")
    if task_id:
        tasks = load_study_tasks()
        task = tasks.get(task_id)
        if task:
            # Summarize caught errors from metrics + actions/messages
            actions = repo.list_actions(g.uid, project_id)
            msgs = repo.list_messages(g.uid, project_id)
            user_texts = [
                a.get("rejectionReason", "") for a in actions
            ] + [
                str(a.get("editNote", "")) for a in actions
            ] + [
                str(m.get("content", "")) for m in msgs if m.get("from") == "user"
            ]
            caught = detect_caught_errors(task_id, user_texts)
            debrief = {
                "taskTitle": task["title"],
                "factSheet": task["factSheet"],
                "plantedErrors": task["plantedErrors"],
                "caughtErrors": caught,
            }

    return jsonify({"rating": metric, "debrief": debrief}), 201


@eval_bp.route("/projects/<project_id>/evaluation-summary", methods=["GET"])
@require_auth
def project_evaluation_summary(project_id: str):
    """Return real logged metrics for the current project and paired comparison across user's data."""
    repo = current_app.extensions["repository"]
    try:
        project = verify_project_ownership(repo, g.uid, project_id)
    except AuthError as exc:
        return jsonify({"error": exc.message}), exc.status_code

    all_projects = repo.list_projects(g.uid)
    paired_comparison = _compute_real_comparison(repo, g.uid, all_projects)
    timing_summary = _compute_timing_summary(repo, g.uid, all_projects)

    return jsonify(
        {
            "projectMode": project.get("mode"),
            "metrics": repo.list_metrics(g.uid, project_id),
            "baselineComparison": paired_comparison,
            "timingSummary": timing_summary,
        }
    ), 200


def _parse_iso_seconds(ts: str | None) -> float | None:
    if not ts:
        return None
    from datetime import datetime

    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _compute_timing_summary(
    repo: Any, uid: str, projects: list[dict[str, Any]]
) -> dict[str, Any]:
    """Compute real measured prompt-to-response time gaps (seconds) for Akyrux.BoT and Baseline."""
    akyrux_gaps: list[float] = []
    baseline_gaps: list[float] = []

    for p in projects[:15]:
        metrics = repo.list_metrics(uid, p["id"])
        pending_call_ts: float | None = None
        pending_baseline_ts: float | None = None

        for m in metrics:
            et = m.get("eventType")
            ts = _parse_iso_seconds(m.get("timestamp"))
            if et == "gemini_proposal_call" and ts is not None:
                pending_call_ts = ts
            elif et == "action_proposed" and ts is not None and pending_call_ts is not None:
                gap = ts - pending_call_ts
                if 0 <= gap <= 300:
                    akyrux_gaps.append(gap)
                pending_call_ts = None
            elif et == "baseline_prompt_sent" and ts is not None:
                pending_baseline_ts = ts
            elif et == "baseline_response_received":
                started = _parse_iso_seconds(m.get("startedAt")) or pending_baseline_ts
                ended = _parse_iso_seconds(m.get("completedAt")) or ts
                if started is not None and ended is not None:
                    gap = ended - started
                    if 0 <= gap <= 300:
                        baseline_gaps.append(gap)
                pending_baseline_ts = None

    def _stats(vals: list[float]) -> dict[str, Any] | None:
        if not vals:
            return None
        return {
            "count": len(vals),
            "avgSeconds": round(sum(vals) / len(vals), 2),
            "lastSeconds": round(vals[-1], 2),
            "minSeconds": round(min(vals), 2),
            "maxSeconds": round(max(vals), 2),
        }

    return {
        "akyrux": _stats(akyrux_gaps),
        "baseline": _stats(baseline_gaps),
    }


def _compute_real_comparison(
    repo: Any, uid: str, projects: list[dict[str, Any]]
) -> dict[str, Any]:
    """Never fabricate results: return hasEnoughData=False until real paired ratings exist."""
    test_projects = [
        p for p in projects if (p.get("mode") or "").startswith("test_")
    ]
    if len(test_projects) < 2:
        return {"hasEnoughData": False, "n": 0}

    by_participant: dict[str, dict[str, dict[str, Any]]] = {}
    for p in test_projects:
        metrics = repo.list_metrics(uid, p["id"])
        rating = next(
            (m for m in reversed(metrics) if m.get("eventType") == "post_task_rating"),
            None,
        )
        if not rating or not rating.get("participantCode"):
            continue
        p_code = rating["participantCode"]
        mode_group = "akyrux" if "akyrux" in (p.get("mode") or "") else "baseline"
        caught_count = len(
            {
                m.get("errorId")
                for m in metrics
                if m.get("eventType") == "planted_error_caught" and m.get("errorId")
            }
        )
        by_participant.setdefault(p_code, {})[mode_group] = {
            "errorCatchPct": (caught_count / 3.0) * 100.0,
            "nasaTlx": float(rating["nasaTlx"]),
            "trust": int(rating["trust"]),
            "perceivedControl": int(rating["perceivedControl"]),
        }

    paired = [
        pair
        for pair in by_participant.values()
        if "akyrux" in pair and "baseline" in pair
    ]
    if len(paired) < 2:
        return {"hasEnoughData": False, "n": len(paired)}

    import statistics

    catch_diffs = [
        p["akyrux"]["errorCatchPct"] - p["baseline"]["errorCatchPct"] for p in paired
    ]
    tlx_diffs = [p["akyrux"]["nasaTlx"] - p["baseline"]["nasaTlx"] for p in paired]
    return {
        "hasEnoughData": True,
        "n": len(paired),
        "medianErrorCatchDiffPp": round(statistics.median(catch_diffs), 2),
        "medianTlxDiff": round(statistics.median(tlx_diffs), 2),
    }
