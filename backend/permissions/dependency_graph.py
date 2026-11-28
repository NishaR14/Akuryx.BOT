"""Dependency graph helpers for non-blocking parallel proposals and stale cascades."""

from __future__ import annotations

from typing import Any


def get_pending_actions(actions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return actions currently awaiting a user decision."""
    return [a for a in actions if a.get("status") == "proposed"]


def has_unresolved_dependencies(
    action: dict[str, Any], actions_by_id: dict[str, dict[str, Any]]
) -> tuple[bool, list[str]]:
    """Return (is_blocked, blocking_ids) based on depends_on."""
    blocking: list[str] = []
    for dep_id in action.get("depends_on", []) or []:
        dep = actions_by_id.get(dep_id)
        if dep is None or dep.get("status") != "executed":
            blocking.append(dep_id)
    return (len(blocking) > 0), blocking


def find_dependent_action_ids(
    root_action_id: str, actions: list[dict[str, Any]]
) -> list[str]:
    """Find all transitive downstream action IDs that depend on root_action_id."""
    dependents_map: dict[str, list[str]] = {}
    for act in actions:
        aid = act["id"]
        for dep_id in act.get("depends_on", []) or []:
            dependents_map.setdefault(dep_id, []).append(aid)

    visited: list[str] = []
    queue = list(dependents_map.get(root_action_id, []))
    seen = set()
    while queue:
        current = queue.pop(0)
        if current in seen:
            continue
        seen.add(current)
        visited.append(current)
        queue.extend(dependents_map.get(current, []))
    return visited
