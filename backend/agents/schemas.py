"""JSON schemas and validation helpers for agent and baseline outputs."""

from __future__ import annotations

from typing import Any
import jsonschema

AGENT_PROPOSAL_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": [
        "actionType",
        "messageType",
        "to",
        "decisionSummary",
        "content",
        "reason",
        "confidence",
    ],
    "properties": {
        "actionType": {
            "type": "string",
            "enum": [
                "web_search",
                "agent_message",
                "plan",
                "file_create",
                "file_edit",
                "preview_run",
                "export",
            ],
        },
        "messageType": {
            "type": "string",
            "enum": ["question", "answer", "brief", "plan", "file", "review"],
        },
        "to": {"type": "string", "enum": ["user", "research", "developer"]},
        "decisionSummary": {"type": "string", "minLength": 1},
        "content": {},
        "reason": {"type": "string", "minLength": 1},
        "confidence": {"type": "number", "minimum": 0.0, "maximum": 1.0},
        "affectedItems": {"type": "array", "items": {"type": "string"}},
        "sources": {"type": "array", "items": {"type": "string"}},
        "assumptions": {"type": "array", "items": {"type": "string"}},
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["claim", "verified"],
                "properties": {
                    "claim": {"type": "string"},
                    "source": {"type": "string"},
                    "verified": {"type": "boolean"},
                },
            },
        },
        "disagreement": {"type": "boolean"},
    },
    "additionalProperties": True,
}

STRUCTURED_MESSAGE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": [
        "id",
        "from",
        "to",
        "type",
        "content",
        "reason",
        "confidence",
        "depends_on",
        "status",
    ],
    "properties": {
        "id": {"type": "string"},
        "from": {"type": "string", "enum": ["research", "developer", "user", "system"]},
        "to": {"type": "string", "enum": ["research", "developer", "user", "all"]},
        "type": {
            "type": "string",
            "enum": ["question", "answer", "brief", "plan", "file", "review", "steering"],
        },
        "content": {},
        "reason": {"type": "string"},
        "confidence": {"type": "number", "minimum": 0.0, "maximum": 1.0},
        "depends_on": {"type": "array", "items": {"type": "string"}},
        "status": {"type": "string"},
    },
}


def validate_agent_proposal(payload: dict[str, Any]) -> dict[str, Any]:
    """Validate an agent output payload against AGENT_PROPOSAL_SCHEMA."""
    jsonschema.validate(instance=payload, schema=AGENT_PROPOSAL_SCHEMA)
    return payload


def validate_structured_message(message: dict[str, Any]) -> dict[str, Any]:
    """Validate a structured inter-agent/user message."""
    jsonschema.validate(instance=message, schema=STRUCTURED_MESSAGE_SCHEMA)
    return message
