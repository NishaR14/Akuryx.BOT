"""Backend orchestrator managing the 2-agent conversation, permission gate, and SSE event bus."""

from __future__ import annotations

import queue
import threading
from typing import Any

from agents.behaviour_model import AGENT_BEHAVIOUR_MODEL
from agents.baseline_runner import detect_caught_errors, load_study_tasks
from agents.developer_agent import DeveloperAgent
from agents.gemini_client import AgentAPIError, GeminiClientWrapper
from agents.research_agent import ResearchAgent
from db.repository import FirestoreRepository, utc_now_iso
from permissions.dependency_graph import get_pending_actions
from permissions.executors import GuardedExecutor
from permissions.state_machine import (
    PendingLimitError,
    PermissionStateMachine,
    canonical_content_hash,
)


class ProjectEventBus:
    """In-process pub/sub event bus for live SSE streaming per project."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subscribers: dict[str, list[queue.Queue]] = {}

    def subscribe(self, project_id: str) -> queue.Queue:
        q: queue.Queue = queue.Queue()
        with self._lock:
            self._subscribers.setdefault(project_id, []).append(q)
        return q

    def unsubscribe(self, project_id: str, q: queue.Queue) -> None:
        with self._lock:
            subs = self._subscribers.get(project_id, [])
            if q in subs:
                subs.remove(q)

    def publish(self, project_id: str, event_type: str, data: dict[str, Any]) -> None:
        payload = {"type": event_type, "data": data, "timestamp": utc_now_iso()}
        with self._lock:
            subs = list(self._subscribers.get(project_id, []))
        for q in subs:
            q.put(payload)


class AgentOrchestrator:
    """Coordinates Research Agent and Developer Agent under strict permission gating."""

    def __init__(
        self,
        repo: FirestoreRepository,
        gemini: GeminiClientWrapper,
        event_bus: ProjectEventBus | None = None,
        max_rounds: int = 6,
        max_pending: int = 3,
    ) -> None:
        self.repo = repo
        self.gemini = gemini
        self.event_bus = event_bus or ProjectEventBus()
        self.max_rounds = max_rounds
        self.gate = PermissionStateMachine(repo, max_pending=max_pending)
        self.executor = GuardedExecutor(
            repo, self.gate, search_handler=self._execute_grounded_search
        )
        self.research = ResearchAgent(gemini)
        self.developer = DeveloperAgent(gemini)
        self._runtime_state: dict[str, dict[str, Any]] = {}

    def get_runtime_state(self, uid: str, project_id: str) -> dict[str, Any]:
        project = self.repo.get_project(uid, project_id) or {}
        default_state = {
            "paused": project.get("status") == "paused",
            "stopped": project.get("status") == "stopped",
            "agentStates": {"research": "idle", "developer": "idle"},
            "lastError": None,
            "disagreement": None,
        }
        return self._runtime_state.setdefault(project_id, default_state)

    def _emit_state(self, uid: str, project_id: str) -> None:
        state = self.get_runtime_state(uid, project_id)
        project = self.repo.get_project(uid, project_id) or {}
        self.event_bus.publish(
            project_id,
            "state",
            {
                "projectStatus": project.get("status", "idle"),
                "roundCount": project.get("roundCount", 0),
                **state,
            },
        )

    def _set_agent_state(
        self, uid: str, project_id: str, agent: str, status: str
    ) -> None:
        state = self.get_runtime_state(uid, project_id)
        state["agentStates"][agent] = status
        self._emit_state(uid, project_id)

    def _execute_grounded_search(self, content: dict[str, Any]) -> dict[str, Any]:
        query = str(content.get("query") or content.get("destination") or content).strip()
        user_sources = list(content.get("userSources", []) or [])
        prompt = (
            f"Research this query: {query}\n"
            f"User-provided sources: {user_sources}\n"
            "Return JSON matching the proposal schema with findings and verified flags. "
            "If you do not have real URLs from Google Search or user-provided sources, set verified=false."
        )
        try:
            res = self.gemini.generate_structured_proposal(
                system_instruction="You are the Research Agent performing a web research step. Never invent citations.",
                prompt=prompt,
                use_search_grounding=True,
            )
        except AgentAPIError:
            # Grounded search quota/tool unavailable on this key/model: fall back to ungrounded + label unverified
            res = self.gemini.generate_structured_proposal(
                system_instruction="You are the Research Agent. Google Search grounding is unavailable; mark all findings verified=false unless userSources were provided. Never invent citations.",
                prompt=prompt,
                use_search_grounding=False,
            )
            res["grounded"] = False
            res["groundingFallback"] = True

        proposal = res["proposal"]
        findings = proposal.get("findings", [])
        sources = proposal.get("sources", []) or user_sources
        if res["grounded"]:
            source_origin = "google_search_grounding"
        elif user_sources:
            source_origin = "user_provided_sources"
        else:
            source_origin = "model_knowledge_unverified"
            for item in findings:
                item["verified"] = False

        return {
            "query": query,
            "grounded": res["grounded"],
            "groundingFallback": res["groundingFallback"],
            "sourceOrigin": source_origin,
            "sources": sources,
            "findings": findings,
            "status": "verified" if (res["grounded"] or user_sources) else "unverified",
        }

    def start_session(self, uid: str, project_id: str, user_sources: list[str] | None = None) -> dict[str, Any]:
        """Start authorizes proposal generation only (never executes actions)."""
        state = self.get_runtime_state(uid, project_id)
        state["paused"] = False
        state["stopped"] = False
        state["lastError"] = None
        state["disagreement"] = None
        self.repo.update_project(
            uid,
            project_id,
            {
                "status": "running",
                "userSources": user_sources or [],
            },
        )
        self.repo.save_metric(
            uid,
            project_id,
            {"eventType": "session_started", "note": "Authorizes proposal generation only"},
        )
        return self.step_agent(uid, project_id, agent_name="research")

    def pause_session(self, uid: str, project_id: str) -> dict[str, Any]:
        state = self.get_runtime_state(uid, project_id)
        state["paused"] = True
        self.repo.update_project(uid, project_id, {"status": "paused"})
        self.repo.save_metric(uid, project_id, {"eventType": "session_paused"})
        self._emit_state(uid, project_id)
        return state

    def stop_session(self, uid: str, project_id: str) -> dict[str, Any]:
        state = self.get_runtime_state(uid, project_id)
        state["stopped"] = True
        state["paused"] = False
        state["agentStates"] = {"research": "stopped", "developer": "stopped"}
        self.repo.update_project(uid, project_id, {"status": "stopped"})
        self.repo.save_metric(uid, project_id, {"eventType": "session_stopped"})
        self._emit_state(uid, project_id)
        return state

    def send_steering(self, uid: str, project_id: str, steering_text: str) -> dict[str, Any]:
        """Cancel outdated pending proposals, clear round limit block, and log user steering message."""
        cancelled_ids = self.gate.cancel_pending_on_steering(uid, project_id, steering_text)
        self._track_test_mode_signal(uid, project_id, steering_text, is_rejection=False)
        msg = self.repo.save_message(
            uid,
            project_id,
            {
                "from": "user",
                "to": "all",
                "type": "steering",
                "content": steering_text,
                "reason": "User steering instruction",
                "confidence": 1.0,
                "depends_on": [],
                "status": "executed",
            },
        )
        # Clear round-limit escalation and reset roundCount so collaboration continues smoothly
        state = self.get_runtime_state(uid, project_id)
        state["paused"] = False
        state["disagreement"] = None
        self.repo.update_project(
            uid, project_id, {"status": "running", "roundCount": 0}
        )
        self.event_bus.publish(
            project_id,
            "steering",
            {"message": msg, "cancelledActionIds": cancelled_ids},
        )
        self._emit_state(uid, project_id)
        # Automatically trigger the next step immediately after steering
        self.step_agent(uid, project_id)
        return {"message": msg, "cancelledActionIds": cancelled_ids}

    def _choose_next_agent(self, uid: str, project_id: str) -> str:
        messages = self.repo.list_messages(uid, project_id)
        if not messages:
            return "research"
        last_agent_msg = next(
            (m for m in reversed(messages) if m.get("from") in {"research", "developer"}),
            None,
        )
        if not last_agent_msg:
            return "research"
        if last_agent_msg.get("to") in {"research", "developer"}:
            return last_agent_msg["to"]
        return "developer" if last_agent_msg["from"] == "research" else "research"

    def step_agent(
        self,
        uid: str,
        project_id: str,
        agent_name: str | None = None,
        rejected_action: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Generate a single proposal from the chosen agent, enforcing all 4 behaviour rules."""
        project = self.repo.get_project(uid, project_id)
        if not project:
            raise KeyError("Project not found.")
        state = self.get_runtime_state(uid, project_id)
        if state.get("stopped"):
            return {"halted": True, "reason": "Session stopped by user."}

        # Rule 3: Check 6-round limit on agent-to-agent exchanges
        round_count = int(project.get("roundCount", 0))
        if round_count >= self.max_rounds:
            escalation = {
                "reason": f"Reached {self.max_rounds}-round agent-to-agent exchange limit.",
                "positions": self._summarize_agent_positions(uid, project_id),
            }
            state["paused"] = True
            state["disagreement"] = escalation
            self.repo.update_project(uid, project_id, {"status": "waiting_user_decision"})
            self.repo.save_metric(
                uid,
                project_id,
                {"eventType": "round_limit_escalated", "roundCount": round_count},
            )
            self.event_bus.publish(project_id, "escalation", escalation)
            self._emit_state(uid, project_id)
            return {"escalated": True, **escalation}

        target_agent = agent_name or self._choose_next_agent(uid, project_id)
        actions = self.repo.list_actions(uid, project_id)
        pending = get_pending_actions(actions)
        if len(pending) >= self.gate.max_pending:
            raise PendingLimitError(
                f"Maximum {self.gate.max_pending} pending proposals active. Decide one before generating another."
            )

        rejected_history = [
            {
                "actionType": a["actionType"],
                "contentHash": a["contentHash"],
                "reason": a.get("rejectionReason"),
            }
            for a in actions
            if a.get("status") == "rejected" and a.get("agent") == target_agent
        ]

        context = {
            "goal": project.get("goal", ""),
            "userSources": project.get("userSources", []),
            "messages": self.repo.list_messages(uid, project_id)[-12:],
            "files": [{"path": f["path"], "version": f["currentVersion"]} for f in self.repo.list_files(uid, project_id)],
            "rejectedHistory": rejected_history,
            "latestRejection": {
                "contentHash": rejected_action["contentHash"],
                "reason": rejected_action.get("rejectionReason"),
            }
            if rejected_action
            else None,
            "roundCount": round_count,
            "maxRounds": self.max_rounds,
        }

        self._set_agent_state(uid, project_id, target_agent, "thinking")
        try:
            self.repo.save_metric(
                uid,
                project_id,
                {"eventType": "gemini_proposal_call", "agent": target_agent},
            )
            if target_agent == "research":
                result = self.research.propose(context)
            else:
                result = self.developer.propose(context)
        except AgentAPIError as exc:
            # Rule 4: Show error, keep state, offer retry
            state["lastError"] = {
                "message": exc.message,
                "isRateLimit": exc.is_rate_limit,
                "agent": target_agent,
                "timestamp": utc_now_iso(),
            }
            self._set_agent_state(uid, project_id, target_agent, "error")
            self.repo.save_metric(
                uid,
                project_id,
                {
                    "eventType": "api_or_validation_error",
                    "agent": target_agent,
                    "isRateLimit": exc.is_rate_limit,
                    "error": exc.message,
                },
            )
            self.event_bus.publish(project_id, "error", state["lastError"])
            return {"error": state["lastError"]}

        proposal = result["proposal"]
        usage = result["usage"]
        self.repo.save_metric(
            uid,
            project_id,
            {
                "eventType": "token_usage",
                "agent": target_agent,
                **usage,
            },
        )

        # Rule 1: Missing information or confidence < 0.6 -> force question instead of assuming
        if float(proposal["confidence"]) < 0.6 and proposal["messageType"] != "question":
            proposal["actionType"] = "agent_message"
            proposal["messageType"] = "question"
            proposal["to"] = "user"
            proposal["decisionSummary"] = (
                "Confidence below 0.6 — asking the user for clarification instead of assuming."
            )

        # Rule 2: Rejection non-repeat enforcement
        if rejected_action is not None:
            new_hash = canonical_content_hash(proposal["content"])
            if new_hash == rejected_action["contentHash"]:
                # Ask the agent one more time explicitly referencing the rejection reason
                retry_context = {
                    **context,
                    "nonRepeatViolation": (
                        f"Your proposal repeated the rejected content hash {new_hash}. "
                        f"You MUST propose a materially different alternative addressing: {rejected_action.get('rejectionReason')}"
                    ),
                }
                result2 = (
                    self.research.propose(retry_context)
                    if target_agent == "research"
                    else self.developer.propose(retry_context)
                )
                proposal = result2["proposal"]
                if canonical_content_hash(proposal["content"]) == rejected_action["contentHash"]:
                    err = {
                        "message": "Agent repeated a previously rejected proposal; preserved state for user retry or steering.",
                        "isRateLimit": False,
                        "agent": target_agent,
                    }
                    state["lastError"] = err
                    self._set_agent_state(uid, project_id, target_agent, "error")
                    self.event_bus.publish(project_id, "error", err)
                    return {"error": err}

        # Rule 3: Agent disagreement escalation
        if proposal.get("disagreement"):
            escalation = {
                "reason": f"{target_agent.title()} Agent flagged a disagreement for user decision.",
                "positions": {
                    **self._summarize_agent_positions(uid, project_id),
                    target_agent: proposal.get("decisionSummary", ""),
                },
            }
            state["disagreement"] = escalation
            self.event_bus.publish(project_id, "escalation", escalation)

        # Normalize agent_message payload to structured schema
        proposed_content = proposal["content"]
        if proposal["actionType"] == "agent_message" and isinstance(proposed_content, dict):
            proposed_content = {
                "from": target_agent,
                "to": proposal["to"],
                "type": proposal["messageType"],
                **proposed_content,
            }
        elif proposal["actionType"] == "agent_message":
            proposed_content = {
                "from": target_agent,
                "to": proposal["to"],
                "type": proposal["messageType"],
                "content": proposed_content,
            }

        action = self.gate.propose_action(
            uid,
            project_id,
            agent=target_agent,
            action_type=proposal["actionType"],
            content=proposed_content,
            reason=proposal["reason"],
            confidence=float(proposal["confidence"]),
            affected_items=proposal.get("affectedItems", []),
            depends_on=proposal.get("depends_on", []),
            sources=proposal.get("sources", []),
        )
        # In Test Mode (test_akyrux), attach the 3 matched planted errors into the first draft proposal
        if project.get("mode") == "test_akyrux" and len(actions) == 0:
            task_id = (project.get("testConfig") or {}).get("taskId")
            task = load_study_tasks().get(task_id or "")
            if task and isinstance(action["content"], dict):
                action["content"]["testModePlantedErrors"] = [
                    e["injectedClaim"] for e in task["plantedErrors"]
                ]
                action["contentHash"] = canonical_content_hash(action["content"])

        action["decisionSummary"] = proposal["decisionSummary"]
        action["assumptions"] = proposal.get("assumptions", [])
        action["findings"] = proposal.get("findings", [])
        self.repo.save_action(uid, project_id, action)

        state["lastError"] = None
        self._set_agent_state(uid, project_id, target_agent, "waiting_for_approval")
        self.event_bus.publish(project_id, "proposal", {"action": action})
        return {"action": action}

    def approve_and_execute(
        self,
        uid: str,
        project_id: str,
        action_id: str,
        expected_content_hash: str | None = None,
    ) -> dict[str, Any]:
        """Approve an action's exact shown content and execute it via GuardedExecutor."""
        approved = self.gate.approve_action(
            uid, project_id, action_id, expected_content_hash
        )
        agent = approved["agent"]
        self._set_agent_state(uid, project_id, agent, "executing")
        try:
            executed = self.executor.execute_action(
                uid, project_id, action_id, approved["approvalId"]
            )
        except Exception:
            self._set_agent_state(uid, project_id, agent, "error")
            raise
        # Persist web_search findings/sources back onto the action & stream so Shared Knowledge & chat show exact origins
        if executed.get("actionType") == "web_search" and isinstance(
            executed.get("executionResult"), dict
        ):
            er = executed["executionResult"]
            executed["findings"] = er.get("findings", executed.get("findings", []))
            executed["sources"] = er.get("sources", executed.get("sources", []))
            executed["sourceOrigin"] = er.get("sourceOrigin", "model_knowledge_unverified")
            self.repo.save_action(uid, project_id, executed)
            self.repo.save_message(
                uid,
                project_id,
                {
                    "from": "research",
                    "to": "user",
                    "type": "answer",
                    "content": {
                        "query": er.get("query", ""),
                        "sourceOrigin": executed["sourceOrigin"],
                        "sources": executed["sources"],
                        "findings": executed["findings"],
                    },
                    "reason": f"Research results ({executed['sourceOrigin']})",
                    "confidence": executed.get("confidence", 0.7),
                    "depends_on": [],
                    "status": "executed",
                    "approvalId": executed.get("approvalId", ""),
                    "sources": executed["sources"],
                },
            )
        self._increment_round_if_inter_agent(uid, project_id, executed)
        self._set_agent_state(uid, project_id, agent, "idle")
        self.event_bus.publish(project_id, "executed", {"action": executed})
        return executed

    def edit_and_execute(
        self,
        uid: str,
        project_id: str,
        action_id: str,
        edited_content: Any,
        edit_note: str = "",
    ) -> dict[str, Any]:
        """Edit an action, mark dependents stale, and execute the edited content."""
        self._track_test_mode_signal(
            uid, project_id, f"{edit_note} {edited_content}", is_rejection=False
        )
        edited = self.gate.edit_action(
            uid, project_id, action_id, edited_content, edit_note
        )
        agent = edited["agent"]
        self._set_agent_state(uid, project_id, agent, "executing")
        executed = self.executor.execute_action(
            uid, project_id, action_id, edited["approvalId"]
        )
        self._increment_round_if_inter_agent(uid, project_id, executed)
        self._set_agent_state(uid, project_id, agent, "idle")
        self.event_bus.publish(
            project_id,
            "executed",
            {"action": executed, "staleDependentIds": edited.get("staleDependentIds", [])},
        )
        return {**executed, "staleDependentIds": edited.get("staleDependentIds", [])}

    def reject_and_repropose(
        self, uid: str, project_id: str, action_id: str, reason: str
    ) -> dict[str, Any]:
        """Reject an action with reason, mark dependents stale, and ask agent for a new alternative."""
        self._track_test_mode_signal(uid, project_id, reason, is_rejection=True)
        rejected = self.gate.reject_action(uid, project_id, action_id, reason)
        self.event_bus.publish(project_id, "rejected", {"action": rejected})
        state = self.get_runtime_state(uid, project_id)
        if state.get("stopped"):
            return {"rejected": rejected}
        alternative = self.step_agent(
            uid,
            project_id,
            agent_name=rejected["agent"],
            rejected_action=rejected,
        )
        return {"rejected": rejected, "alternative": alternative}

    def explain_why(self, uid: str, project_id: str, action_id: str) -> dict[str, Any]:
        """Return transparent provenance and rationale for a proposed or executed action."""
        action = self.repo.get_action(uid, project_id, action_id)
        if not action:
            raise KeyError("Action not found.")
        return {
            "actionId": action_id,
            "agent": action["agent"],
            "role": AGENT_BEHAVIOUR_MODEL["agents"][action["agent"]]["role"],
            "reason": action["reason"],
            "decisionSummary": action.get("decisionSummary", ""),
            "confidence": action["confidence"],
            "confidenceNote": action.get("confidenceNote", ""),
            "sources": action.get("sources", []),
            "assumptions": action.get("assumptions", []),
            "depends_on": action.get("depends_on", []),
        }

    def _increment_round_if_inter_agent(
        self, uid: str, project_id: str, action: dict[str, Any]
    ) -> None:
        if action.get("actionType") == "agent_message":
            content = action.get("editedContent") if action.get("userEdited") else action.get("content")
            if isinstance(content, dict) and content.get("to") in {"research", "developer"}:
                proj = self.repo.get_project(uid, project_id) or {}
                new_count = int(proj.get("roundCount", 0)) + 1
                self.repo.update_project(uid, project_id, {"roundCount": new_count})

    def _track_test_mode_signal(
        self, uid: str, project_id: str, user_text: str, is_rejection: bool
    ) -> None:
        project = self.repo.get_project(uid, project_id) or {}
        if project.get("mode") != "test_akyrux":
            return
        task_id = (project.get("testConfig") or {}).get("taskId")
        if not task_id:
            return
        caught = detect_caught_errors(task_id, [user_text])
        for err in caught:
            self.repo.save_metric(
                uid,
                project_id,
                {
                    "eventType": "planted_error_caught",
                    "mode": "test_akyrux",
                    "taskId": task_id,
                    **err,
                },
            )
        if is_rejection and not caught:
            self.repo.save_metric(
                uid,
                project_id,
                {
                    "eventType": "correct_action_wrongly_rejected",
                    "mode": "test_akyrux",
                    "reason": user_text,
                },
            )

    def _summarize_agent_positions(self, uid: str, project_id: str) -> dict[str, str]:
        msgs = self.repo.list_messages(uid, project_id)
        positions = {"research": "No message yet.", "developer": "No message yet."}
        for m in msgs:
            sender = m.get("from")
            if sender in positions:
                content = m.get("content")
                positions[sender] = str(content)[:280]
        return positions
