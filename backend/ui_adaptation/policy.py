"""Contextual bandit & behavioral signal model for Self-Learning UI Management."""

from __future__ import annotations

import math
import random
from typing import Any

from db.repository import utc_now_iso

UI_ARMS: dict[str, dict[str, Any]] = {
    "balanced": {
        "id": "balanced",
        "layout": "balanced",
        "autoExpandWhy": False,
        "preferredRightTab": "deliverable",
        "showQuickSteerChips": False,
        "description": "Balanced 25/45/30 layout with compact cards",
    },
    "deliverable_wide": {
        "id": "deliverable_wide",
        "layout": "deliverable_wide",
        "autoExpandWhy": False,
        "preferredRightTab": "deliverable",
        "showQuickSteerChips": True,
        "description": "Wider 19/43/38 deliverable preview + quick-steer chips",
    },
    "clarity_expanded": {
        "id": "clarity_expanded",
        "layout": "stream_wide",
        "autoExpandWhy": True,
        "preferredRightTab": "knowledge",
        "showQuickSteerChips": True,
        "description": "Auto-expanded Why?/Sources, Shared Knowledge focus, quick-steer chips",
    },
}

FRICTION_WEIGHTS: dict[str, float] = {
    "why_clicked": 1.0,
    "json_toggled": 0.8,
    "fullscreen_opened": 0.7,
    "tab_switched": 0.4,
    "edit_abandoned": 1.5,
    "file_undo": 2.0,
    "ux_thumbs_down": 2.5,
    "ux_thumbs_up": -0.5,
}


def compute_friction_and_reward(signals: list[dict[str, Any]]) -> tuple[float, float]:
    """Compute UX friction score (lower is better) and normalized reward in (0, 1]."""
    friction = 0.0
    decision_times_s: list[float] = []
    for sig in signals:
        kind = sig.get("signalType", "")
        friction += FRICTION_WEIGHTS.get(kind, 0.2)
        if kind == "decision_completed" and sig.get("decisionTimeMs") is not None:
            sec = max(0.0, float(sig["decisionTimeMs"]) / 1000.0)
            decision_times_s.append(sec)

    if decision_times_s:
        avg_sec = sum(decision_times_s) / len(decision_times_s)
        friction += min(avg_sec / 20.0, 2.0)

    friction = max(0.0, friction)
    reward = 1.0 / (1.0 + friction)
    return round(friction, 3), round(reward, 4)


class SelfLearningUIManager:
    """UCB1 contextual bandit with Static and Random Placebo causal evaluation arms."""

    def __init__(self, db: Any, rng_seed: int | None = None) -> None:
        self.db = db
        self._rng = random.Random(rng_seed)

    def _policy_ref(self, uid: str) -> Any:
        return self.db.collection("users").document(uid).collection("ui_model").document("policy")

    def get_or_init_state(self, uid: str) -> dict[str, Any]:
        snap = self._policy_ref(uid).get()
        if snap.exists:
            data = snap.to_dict() or {}
            if "contexts" in data:
                return data
        state = {
            "totalUpdates": 0,
            "contexts": {},
            "signalCounts": {},
            "updatedAt": utc_now_iso(),
        }
        self._policy_ref(uid).set(state)
        return state

    def reset_user_policy(self, uid: str) -> dict[str, Any]:
        state = {
            "totalUpdates": 0,
            "contexts": {},
            "signalCounts": {},
            "resetAt": utc_now_iso(),
            "updatedAt": utc_now_iso(),
        }
        self._policy_ref(uid).set(state)
        return state

    def _context_key(self, has_files: bool, has_pending_questions: bool) -> str:
        if has_files:
            return "deliverable_ready"
        if has_pending_questions:
            return "clarification_needed"
        return "planning"

    def select_ui_config(
        self,
        uid: str,
        *,
        experiment_arm: str = "adaptive",
        has_files: bool = False,
        has_pending_questions: bool = False,
    ) -> dict[str, Any]:
        """Select UI configuration under 'static', 'random_placebo', or 'adaptive' (UCB1)."""
        if experiment_arm == "static":
            return {
                **UI_ARMS["balanced"],
                "experimentArm": "static",
                "reason": "Static baseline interface (no adaptation).",
            }

        if experiment_arm == "random_placebo":
            arm_id = self._rng.choice(list(UI_ARMS.keys()))
            return {
                **UI_ARMS[arm_id],
                "experimentArm": "random_placebo",
                "reason": "Random placebo UI arm (causal control).",
            }

        state = self.get_or_init_state(uid)
        ctx = self._context_key(has_files, has_pending_questions)
        ctx_stats = state.get("contexts", {}).get(ctx, {})
        total_pulls = sum(int(v.get("pulls", 0)) for v in ctx_stats.values())

        # Explore untried arms first, then pick highest UCB1 upper confidence bound
        chosen_id = None
        for arm_id in UI_ARMS:
            if int(ctx_stats.get(arm_id, {}).get("pulls", 0)) == 0:
                chosen_id = arm_id
                break

        if chosen_id is None:
            best_score = -1.0
            for arm_id in UI_ARMS:
                stats = ctx_stats[arm_id]
                pulls = int(stats["pulls"])
                mean_r = float(stats["rewardSum"]) / pulls
                bonus = math.sqrt(2.0 * math.log(max(total_pulls, 1)) / pulls)
                ucb = mean_r + 0.35 * bonus
                if ucb > best_score:
                    best_score = ucb
                    chosen_id = arm_id

        arm = dict(UI_ARMS[chosen_id or "balanced"])
        sig_counts = state.get("signalCounts", {})
        adaptations: list[str] = []
        if int(sig_counts.get("why_clicked", 0)) >= 2 or int(sig_counts.get("json_toggled", 0)) >= 2:
            arm["autoExpandWhy"] = True
            adaptations.append("auto-expanded Why? from repeated clarity checks")
        if int(sig_counts.get("fullscreen_opened", 0)) >= 1:
            arm["layout"] = "deliverable_wide"
            adaptations.append("widened Deliverable pane from Full Screen usage")
        if int(sig_counts.get("edit_abandoned", 0)) >= 1:
            arm["showQuickSteerChips"] = True
            adaptations.append("enabled quick-steer chips from edit abandons")

        reason = (
            f"Learned policy '{arm['id']}' ({total_pulls} episodes)"
            + (f": {', '.join(adaptations)}" if adaptations else f" for '{ctx}'")
            if total_pulls > 0
            else f"Exploring '{arm['id']}' for context '{ctx}'."
        )
        return {
            **arm,
            "context": ctx,
            "experimentArm": "adaptive",
            "totalUpdates": int(state.get("totalUpdates", 0)),
            "armStats": ctx_stats,
            "reason": reason,
        }

    def record_episode_reward(
        self,
        uid: str,
        *,
        arm_id: str,
        context: str,
        signals: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Update UCB1 statistics for (context, arm_id) from observed behavioral friction."""
        if arm_id not in UI_ARMS:
            arm_id = "balanced"
        friction, reward = compute_friction_and_reward(signals)
        state = self.get_or_init_state(uid)
        contexts = state.setdefault("contexts", {})
        ctx_map = contexts.setdefault(context, {})
        arm_stats = ctx_map.setdefault(arm_id, {"pulls": 0, "rewardSum": 0.0, "frictionSum": 0.0})
        arm_stats["pulls"] = int(arm_stats["pulls"]) + 1
        arm_stats["rewardSum"] = round(float(arm_stats["rewardSum"]) + reward, 4)
        arm_stats["frictionSum"] = round(float(arm_stats["frictionSum"]) + friction, 4)

        sig_counts = state.setdefault("signalCounts", {})
        for s in signals:
            kind = s.get("signalType", "")
            if kind:
                sig_counts[kind] = int(sig_counts.get(kind, 0)) + 1

        state["totalUpdates"] = int(state.get("totalUpdates", 0)) + 1
        state["updatedAt"] = utc_now_iso()
        self._policy_ref(uid).set(state)
        return {"armId": arm_id, "context": context, "friction": friction, "reward": reward}
