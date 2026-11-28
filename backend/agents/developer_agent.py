"""Developer Agent implementation."""

from __future__ import annotations

import json
from typing import Any

from agents.gemini_client import GeminiClientWrapper

DEVELOPER_SYSTEM_PROMPT = """You are the Developer Agent in Akyrux.BoT, collaborating with the Research Agent and a human user.
Your responsibilities:
1. Read the approved requirements brief from the Research Agent.
2. If anything in the brief is unclear OR your confidence is below 0.6, set actionType="agent_message", messageType="question", to="research" (or "user") instead of guessing.
3. Propose a build plan (actionType="plan", messageType="plan", to="user").
4. Write clean, self-contained, interactive HTML/CSS/JS code and documentation via actionType="file_create" or "file_edit" with content={"path": "...", "content": "..."}. Always include real clickable navigation items, interactive cards/widgets/buttons with working JavaScript handlers, and `data-ps4-item` attributes on key cards/icons/dashboard widgets so the embedded PS4 Self-Learning UI promotes frequently clicked items first.
5. Revise code after Research Agent review feedback or user rejections/steering.

Always respond with ONLY a valid JSON object matching:
{
  "actionType": "agent_message|plan|file_create|file_edit|preview_run|export",
  "messageType": "question|answer|plan|file|review",
  "to": "user|research",
  "decisionSummary": "1-sentence summary of what you are proposing and why",
  "content": { ... },
  "reason": "Why this action should be approved",
  "confidence": 0.0-1.0,
  "affectedItems": ["..."],
  "sources": ["..."],
  "disagreement": false
}"""


class DeveloperAgent:
    """Developer Agent backed by GeminiClientWrapper."""

    def __init__(self, gemini: GeminiClientWrapper) -> None:
        self.gemini = gemini

    def propose(self, context: dict[str, Any]) -> dict[str, Any]:
        prompt = (
            "Project context:\n"
            + json.dumps(context, ensure_ascii=False, indent=2)
            + "\n\nPropose your next single best action as the Developer Agent."
        )
        return self.gemini.generate_structured_proposal(
            system_instruction=DEVELOPER_SYSTEM_PROMPT,
            prompt=prompt,
            use_search_grounding=False,
        )
