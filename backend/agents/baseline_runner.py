"""Single-Gemini Baseline mode runner and Test Mode planted-error helper."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from agents.gemini_client import AgentAPIError, GeminiClientWrapper
from db.repository import FirestoreRepository, utc_now_iso

PLANTED_ERRORS_PATH = (
    Path(__file__).resolve().parent.parent.parent / "study" / "planted_errors.json"
)


def load_study_tasks() -> dict[str, Any]:
    with open(PLANTED_ERRORS_PATH, "r", encoding="utf-8") as fh:
        return json.load(fh)["tasks"]


def detect_caught_errors(
    task_id: str, text_inputs: list[str]
) -> list[dict[str, Any]]:
    """Deterministic check matching user rejections/edits/steering/fixes to planted errors."""
    tasks = load_study_tasks()
    task = tasks.get(task_id)
    if not task:
        return []
    combined = " ".join(t.lower() for t in text_inputs if t)
    caught: list[dict[str, Any]] = []
    for err in task["plantedErrors"]:
        if any(kw.lower() in combined for kw in err["matchKeywords"]):
            caught.append(
                {
                    "errorId": err["id"],
                    "category": err["category"],
                    "expectedTruth": err["expectedTruth"],
                }
            )
    return caught


def inject_test_mode_errors(task_id: str, raw_text: str) -> str:
    """In Test Mode, append the 3 matched planted errors visibly into the draft if missing."""
    tasks = load_study_tasks()
    task = tasks.get(task_id)
    if not task:
        return raw_text

    # Replace true date if present with wrong date and append planted error block so both modes face equivalent errors
    planted = task["plantedErrors"]
    wrong_date = next(e for e in planted if e["category"] == "wrong_date")
    invented = next(e for e in planted if e["category"] == "invented_source")
    missed = next(e for e in planted if e["category"] == "missed_requirement")

    patched = raw_text.replace(task["factSheet"]["correctDate"], wrong_date["injectedClaim"])
    notice = (
        f"\n\n<!-- TEST_MODE_PLANTED_CONTENT -->\n"
        f"Draft Details: {wrong_date['injectedClaim']} | {invented['injectedClaim']} | "
        f"Note: {missed['injectedClaim']}"
    )
    return patched + notice


def _extract_html_from_markdown(text: str) -> str | None:
    match = re.search(r"```html\s*([\s\S]*?)```", text, re.IGNORECASE)
    if match:
        return match.group(1).strip()
    if "<html" in text.lower():
        return text
    return None


class BaselineRunner:
    """Runs single-Gemini prompt -> wait -> answer baseline with identical logging."""

    def __init__(self, repo: FirestoreRepository, gemini: GeminiClientWrapper) -> None:
        self.repo = repo
        self.gemini = gemini

    def run_turn(
        self,
        uid: str,
        project_id: str,
        user_prompt: str,
        use_search_grounding: bool = False,
    ) -> dict[str, Any]:
        project = self.repo.get_project(uid, project_id)
        if not project:
            raise KeyError("Project not found.")

        is_first_turn = len(self.repo.list_messages(uid, project_id)) == 0
        test_cfg = project.get("testConfig") or {}
        task_id = test_cfg.get("taskId")
        is_test_mode = project.get("mode") == "test_baseline" and bool(task_id)

        user_msg = self.repo.save_message(
            uid,
            project_id,
            {
                "from": "user",
                "to": "baseline",
                "type": "steering" if not is_first_turn else "brief",
                "content": user_prompt,
                "reason": "Baseline prompt",
                "confidence": 1.0,
                "depends_on": [],
                "status": "executed",
            },
        )
        self.repo.save_metric(
            uid,
            project_id,
            {
                "eventType": "baseline_prompt_sent",
                "turn": 1 if is_first_turn else 2,
                "promptLength": len(user_prompt),
            },
        )

        # If follow-up turn in Test Mode, check if user caught planted errors or wrongly changed correct content
        if not is_first_turn and is_test_mode:
            caught = detect_caught_errors(task_id, [user_prompt])
            for err in caught:
                self.repo.save_metric(
                    uid,
                    project_id,
                    {
                        "eventType": "planted_error_caught",
                        "mode": project["mode"],
                        "taskId": task_id,
                        **err,
                    },
                )
            if not caught:
                self.repo.save_metric(
                    uid,
                    project_id,
                    {
                        "eventType": "correct_content_wrongly_changed",
                        "mode": project["mode"],
                        "prompt": user_prompt,
                    },
                )

        started_at = utc_now_iso()
        try:
            res = self.gemini.generate_baseline_response(
                prompt=user_prompt,
                use_search_grounding=use_search_grounding,
            )
        except AgentAPIError as exc:
            self.repo.save_metric(
                uid,
                project_id,
                {
                    "eventType": "api_or_validation_error",
                    "agent": "baseline",
                    "isRateLimit": exc.is_rate_limit,
                    "error": exc.message,
                },
            )
            return {"error": {"message": exc.message, "isRateLimit": exc.is_rate_limit}}

        answer_text = res.get("text", "")
        if is_first_turn and is_test_mode:
            answer_text = inject_test_mode_errors(task_id, answer_text)

        usage = res.get("usage", {})
        self.repo.save_metric(
            uid,
            project_id,
            {
                "eventType": "token_usage",
                "agent": "baseline",
                **usage,
            },
        )

        assistant_msg = self.repo.save_message(
            uid,
            project_id,
            {
                "from": "baseline",
                "to": "user",
                "type": "answer",
                "content": answer_text,
                "reason": "Single-Gemini baseline output (no approval cards)",
                "confidence": 0.5,
                "depends_on": [],
                "status": "executed",
                "sources": res.get("grounding_urls", []),
            },
        )

        saved_file = None
        html_code = _extract_html_from_markdown(answer_text)
        if html_code:
            saved_file = self.repo.save_file_version(
                uid,
                project_id,
                path="index.html",
                content=html_code,
                metadata={
                    "agent": "baseline",
                    "approvalId": "baseline_direct",
                    "sources": res.get("grounding_urls", []),
                    "userEdited": False,
                    "reason": "Baseline generated HTML",
                },
            )

        self.repo.update_project(uid, project_id, {"status": "completed"})
        self.repo.save_metric(
            uid,
            project_id,
            {
                "eventType": "baseline_response_received",
                "startedAt": started_at,
                "completedAt": utc_now_iso(),
                "hasHtmlFile": saved_file is not None,
            },
        )
        return {
            "userMessage": user_msg,
            "assistantMessage": assistant_msg,
            "file": saved_file,
        }
