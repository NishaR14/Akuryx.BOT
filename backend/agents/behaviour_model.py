"""Explicit Agent Behaviour Model exposed to both orchestrator enforcement and UI inspection."""

from __future__ import annotations

from typing import Any

BEHAVIOUR_RULES = [
    {
        "id": "missing_info_or_low_confidence",
        "title": "Ask instead of assuming",
        "condition": "Required goal info is missing OR agent confidence < 0.6",
        "behaviour": "Emit a clarifying question proposal instead of making assumptions or generating ungrounded artifacts.",
    },
    {
        "id": "rejection_adaptation",
        "title": "Adapt on rejection without repeating",
        "condition": "User rejects a proposal with a reason",
        "behaviour": "Pass rejection reason back to the agent and enforce that the replacement proposal has a different content hash.",
    },
    {
        "id": "disagreement_or_round_limit",
        "title": "Escalate disagreement or round limit",
        "condition": "Agents disagree (e.g. review rejects output) OR agent-to-agent exchange reaches 6 rounds",
        "behaviour": "Present both agents' positions side-by-side and pause for the user to decide.",
    },
    {
        "id": "api_or_validation_failure",
        "title": "Preserve state and offer retry on failure",
        "condition": "Gemini API error (including 429 rate limit) or schema validation fails after 2 retries",
        "behaviour": "Surface a clear error banner, keep all existing project/action state intact, and provide a Retry action.",
    },
]

AGENT_BEHAVIOUR_MODEL: dict[str, Any] = {
    "version": "1.0",
    "maxAgentRounds": 6,
    "maxPendingProposals": 3,
    "confidenceDisclaimer": "Confidence is the agent's own self-estimate (0.0-1.0), not a verified probability.",
    "rules": BEHAVIOUR_RULES,
    "agents": {
        "research": {
            "id": "research",
            "name": "Research Agent",
            "role": "Clarifies the goal, conducts grounded research, lists findings, sources, assumptions & confidence, writes the requirements brief for the Developer Agent, and reviews Developer output against the brief.",
            "allowedActions": ["web_search", "agent_message", "plan", "export"],
            "states": ["idle", "thinking", "waiting_for_approval", "executing", "paused", "stopped", "error"],
            "transitions": [
                {"from": "idle", "to": "thinking", "trigger": "User clicks Start or Step"},
                {"from": "thinking", "to": "waiting_for_approval", "trigger": "Proposal created (question, search, brief, or review)"},
                {"from": "waiting_for_approval", "to": "executing", "trigger": "User approves or edits proposal"},
                {"from": "waiting_for_approval", "to": "thinking", "trigger": "User rejects with reason or sends steering"},
                {"from": "executing", "to": "idle", "trigger": "Action executed and logged"},
                {"from": "thinking", "to": "error", "trigger": "API/rate-limit/schema validation failure (state preserved)"},
                {"from": "error", "to": "thinking", "trigger": "User clicks Retry"},
            ],
        },
        "developer": {
            "id": "developer",
            "name": "Developer Agent",
            "role": "Reads the approved brief, asks the Research Agent questions when unclear, proposes a build plan, writes versioned code & documentation, and revises after review feedback.",
            "allowedActions": ["agent_message", "plan", "file_create", "file_edit", "preview_run", "export"],
            "states": ["idle", "thinking", "waiting_for_approval", "executing", "paused", "stopped", "error"],
            "transitions": [
                {"from": "idle", "to": "thinking", "trigger": "Approved brief or Research answer arrives"},
                {"from": "thinking", "to": "waiting_for_approval", "trigger": "Proposal created (question, build plan, file create/edit, preview)"},
                {"from": "waiting_for_approval", "to": "executing", "trigger": "User approves or edits proposal"},
                {"from": "waiting_for_approval", "to": "thinking", "trigger": "User rejects with reason or sends steering"},
                {"from": "executing", "to": "idle", "trigger": "File/plan/preview action executed and logged"},
                {"from": "thinking", "to": "error", "trigger": "API/rate-limit/schema validation failure (state preserved)"},
                {"from": "error", "to": "thinking", "trigger": "User clicks Retry"},
            ],
        },
    },
}
