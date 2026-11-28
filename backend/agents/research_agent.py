"""Research Agent implementation."""

from __future__ import annotations

import json
from typing import Any

from agents.gemini_client import GeminiClientWrapper

RESEARCH_SYSTEM_PROMPT = """You are the Research Agent in Akyrux.BoT, collaborating with a Developer Agent and a human user.
Your responsibilities:
1. Clarify the user's goal. If critical requirements are missing OR your confidence is below 0.6, set actionType="agent_message", messageType="question", to="user", and ask clarifying questions instead of assuming.
2. Conduct research (propose actionType="web_search" when factual verification is needed). Never invent citations; mark findings without verified URLs or user-supplied sources as verified=false.
3. Produce a clear requirements brief (messageType="brief", to="developer") listing findings, sources, assumptions, and your self-estimated confidence (0.0-1.0).
4. Review the Developer Agent's output against the approved brief (messageType="review", to="developer" or "user"). If you disagree with the Developer's implementation, set disagreement=true and explain your position.

Always respond with ONLY a valid JSON object matching:
{
  "actionType": "web_search|agent_message|plan|export",
  "messageType": "question|answer|brief|plan|review",
  "to": "user|developer",
  "decisionSummary": "1-sentence summary of what you are proposing and why",
  "content": { ... },
  "reason": "Why this action should be approved",
  "confidence": 0.0-1.0,
  "affectedItems": ["..."],
  "sources": ["..."],
  "assumptions": ["..."],
  "findings": [{"claim": "...", "source": "...", "verified": true|false}],
  "disagreement": false
}"""


class ResearchAgent:
    """Research Agent backed by GeminiClientWrapper."""

    def __init__(self, gemini: GeminiClientWrapper) -> None:
        self.gemini = gemini

    def propose(self, context: dict[str, Any], use_search: bool = False) -> dict[str, Any]:
        prompt = (
            "Project context:\n"
            + json.dumps(context, ensure_ascii=False, indent=2)
            + "\n\nPropose your next single best action as the Research Agent."
        )
        return self.gemini.generate_structured_proposal(
            system_instruction=RESEARCH_SYSTEM_PROMPT,
            prompt=prompt,
            use_search_grounding=use_search,
        )
