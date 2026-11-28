"""Phase 3 tests: Gemini SDK wrapper, schema retries, 429 backoff, grounding fallback, and all 4 agent behaviour rules."""

from __future__ import annotations

import json
import pytest

from agents.behaviour_model import AGENT_BEHAVIOUR_MODEL
from agents.gemini_client import (
    AgentAPIError,
    GeminiClientWrapper,
    SchemaValidationExhaustedError,
)
from agents.orchestrator import AgentOrchestrator
from db.repository import FirestoreRepository


def _make_proposal_json(**overrides) -> str:
    base = {
        "actionType": "agent_message",
        "messageType": "brief",
        "to": "developer",
        "decisionSummary": "Share verified requirements brief.",
        "content": {"summary": "Build event page", "requirements": ["Schedule", "RSVP"]},
        "reason": "Brief clarifies scope before coding",
        "confidence": 0.82,
        "affectedItems": ["requirements.md"],
        "sources": ["https://example.edu/fest"],
        "assumptions": ["Static HTML/CSS/JS output"],
        "findings": [{"claim": "Event is on March 15", "source": "https://example.edu/fest", "verified": True}],
        "disagreement": False,
    }
    base.update(overrides)
    return json.dumps(base)


def test_schema_validation_retries_twice_and_fails_on_third():
    attempts = {"count": 0}

    def flaky_caller(**kwargs):
        attempts["count"] += 1
        if attempts["count"] < 3:
            return {"text": "not valid json", "usage": {"inputTokens": 5, "outputTokens": 5, "totalTokens": 10}}
        return {"text": _make_proposal_json(), "usage": {"inputTokens": 10, "outputTokens": 10, "totalTokens": 20}}

    client = GeminiClientWrapper(api_key="k", raw_caller=flaky_caller)
    res = client.generate_structured_proposal("sys", "prompt")
    assert res["attempts"] == 3
    assert res["usage"]["totalTokens"] == 40

    # Always invalid -> exhausts 2 retries (3 total calls) and raises
    bad_calls = {"count": 0}

    def always_bad(**kwargs):
        bad_calls["count"] += 1
        return {"text": json.dumps({"actionType": "invalid_type"}), "usage": {}}

    client_bad = GeminiClientWrapper(api_key="k", raw_caller=always_bad)
    with pytest.raises(SchemaValidationExhaustedError):
        client_bad.generate_structured_proposal("sys", "prompt")
    assert bad_calls["count"] == 3


def test_rate_limit_429_exponential_backoff_and_state_preserved(firestore_db):
    sleeps = []
    calls = {"count": 0}

    def rate_limited_caller(**kwargs):
        calls["count"] += 1
        err = RuntimeError("429 RESOURCE_EXHAUSTED")
        err.code = 429
        raise err

    repo = FirestoreRepository(firestore_db)
    proj = repo.create_project("uid-alice", "RateLimit", "Build site")
    gemini = GeminiClientWrapper(
        api_key="k",
        sleep_fn=lambda s: sleeps.append(s),
        raw_caller=rate_limited_caller,
    )
    orch = AgentOrchestrator(repo, gemini)
    res = orch.start_session("uid-alice", proj["id"])
    assert "error" in res
    assert res["error"]["isRateLimit"] is True
    assert sleeps == [1.0, 2.0, 4.0]
    assert calls["count"] == 4  # initial + 3 backoff retries
    assert orch.get_runtime_state("uid-alice", proj["id"])["agentStates"]["research"] == "error"
    # Existing project & files remain untouched; retry is possible
    assert repo.get_project("uid-alice", proj["id"])["status"] == "running"


def test_rule_1_low_confidence_forces_question(firestore_db):
    def low_conf_caller(**kwargs):
        return {
            "text": _make_proposal_json(
                actionType="plan",
                messageType="plan",
                to="user",
                confidence=0.45,
                content={"steps": ["Assume date is Jan 1"]},
            ),
            "usage": {"inputTokens": 10, "outputTokens": 10, "totalTokens": 20},
        }

    repo = FirestoreRepository(firestore_db)
    proj = repo.create_project("uid-alice", "LowConf", "Build ambiguous site")
    orch = AgentOrchestrator(repo, GeminiClientWrapper(api_key="k", raw_caller=low_conf_caller))

    res = orch.start_session("uid-alice", proj["id"])
    action = res["action"]
    # Start only proposes; does not execute
    assert action["status"] == "proposed"
    assert repo.list_messages("uid-alice", proj["id"]) == []
    # Rule 1 converts low-confidence (<0.6) non-question into a clarifying question
    assert action["actionType"] == "agent_message"
    assert action["content"]["type"] == "question"
    assert action["content"]["to"] == "user"


def test_rule_2_rejection_passes_reason_and_blocks_repeat(firestore_db):
    responses = [
        _make_proposal_json(content={"from": "research", "to": "developer", "type": "brief", "body": "Draft A"}),
        # First retry repeats exact same content -> orchestrator blocks and asks again
        _make_proposal_json(content={"from": "research", "to": "developer", "type": "brief", "body": "Draft A"}),
        # Second attempt adapts with new content
        _make_proposal_json(content={"from": "research", "to": "developer", "type": "brief", "body": "Draft B with accessibility"}),
    ]
    seen_prompts = []

    def seq_caller(**kwargs):
        seen_prompts.append(kwargs["prompt"])
        return {"text": responses.pop(0), "usage": {"inputTokens": 5, "outputTokens": 5, "totalTokens": 10}}

    repo = FirestoreRepository(firestore_db)
    proj = repo.create_project("uid-alice", "RejectTest", "Build accessible page")
    orch = AgentOrchestrator(repo, GeminiClientWrapper(api_key="k", raw_caller=seq_caller))

    first = orch.start_session("uid-alice", proj["id"])["action"]
    rej = orch.reject_and_repropose("uid-alice", proj["id"], first["id"], "Include WCAG contrast requirements")

    assert rej["rejected"]["status"] == "rejected"
    assert "Include WCAG contrast requirements" in seen_prompts[1]
    assert "Draft B with accessibility" in json.dumps(rej["alternative"]["action"]["content"])


def test_rule_3_disagreement_and_6_round_limit_escalate_to_user(firestore_db):
    def disagree_caller(**kwargs):
        return {
            "text": _make_proposal_json(
                actionType="agent_message",
                messageType="review",
                to="developer",
                disagreement=True,
                decisionSummary="Research disagrees with skipping mobile layout.",
            ),
            "usage": {"inputTokens": 5, "outputTokens": 5, "totalTokens": 10},
        }

    repo = FirestoreRepository(firestore_db)
    proj = repo.create_project("uid-alice", "EscalateTest", "Build site")
    orch = AgentOrchestrator(repo, GeminiClientWrapper(api_key="k", raw_caller=disagree_caller))

    orch.start_session("uid-alice", proj["id"])
    state = orch.get_runtime_state("uid-alice", proj["id"])
    assert state["disagreement"] is not None

    # Now simulate hitting 6-round limit
    repo.update_project("uid-alice", proj["id"], {"roundCount": 6})
    esc = orch.step_agent("uid-alice", proj["id"])
    assert esc["escalated"] is True
    assert "6-round" in esc["reason"]
    assert "research" in esc["positions"] and "developer" in esc["positions"]


def test_search_grounding_fallback_marks_unverified_without_inventing_sources(firestore_db):
    def grounding_error_caller(**kwargs):
        if kwargs.get("use_search_grounding"):
            raise RuntimeError("INVALID_ARGUMENT: google_search tool not supported on this key")
        return {
            "text": _make_proposal_json(
                actionType="web_search",
                sources=[],
                findings=[{"claim": "Tech fest has 3 tracks", "source": "", "verified": True}],
            ),
            "usage": {"inputTokens": 5, "outputTokens": 5, "totalTokens": 10},
        }

    repo = FirestoreRepository(firestore_db)
    proj = repo.create_project("uid-alice", "SearchFallback", "Check tech fest")
    orch = AgentOrchestrator(repo, GeminiClientWrapper(api_key="k", raw_caller=grounding_error_caller))
    res = orch._execute_grounded_search({"query": "college tech fest", "userSources": []})

    assert res["groundingFallback"] is True
    assert res["status"] == "unverified"
    assert res["findings"][0]["verified"] is False


def test_behaviour_model_documents_required_elements():
    assert AGENT_BEHAVIOUR_MODEL["maxAgentRounds"] == 6
    assert set(AGENT_BEHAVIOUR_MODEL["agents"].keys()) == {"research", "developer"}
    assert len(AGENT_BEHAVIOUR_MODEL["rules"]) == 4
