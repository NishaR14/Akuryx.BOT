import React, { useEffect } from "react";

export default function BehaviourModelModal({ model, open, onClose }) {
  useEffect(() => {
    if (!open) return;
    function onKey(e) {
      if (e.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open || !model) return null;

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="behaviour-modal-title"
    >
      <div className="panel panel-glow modal-card">
        <div className="modal-header">
          <h2 id="behaviour-modal-title" style={{ margin: 0 }}>
            Agent Behaviour Model
          </h2>
          <button type="button" className="btn btn-ghost" onClick={onClose}>
            Close
          </button>
        </div>

        <p style={{ color: "var(--text-secondary)", fontSize: "0.9rem" }}>
          {model.confidenceDisclaimer} Max {model.maxAgentRounds} agent-to-agent
          rounds; max {model.maxPendingProposals} pending proposals.
        </p>

        <div className="behaviour-grid">
          {Object.values(model.agents || {}).map((agent) => (
            <div key={agent.id} className="subpanel">
              <h3>{agent.name}</h3>
              <p style={{ fontSize: "0.88rem", color: "var(--text-secondary)" }}>
                {agent.role}
              </p>
              <p className="meta-line">
                <strong>Allowed actions:</strong> {agent.allowedActions.join(", ")}
              </p>
              <p className="meta-line">
                <strong>States:</strong> {agent.states.join(" -> ")}
              </p>
              <ul className="transitions-list">
                {agent.transitions.map((t, i) => (
                  <li key={i}>
                    <code>{t.from}</code> &rarr; <code>{t.to}</code>: {t.trigger}
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>

        <h3 style={{ marginTop: 18 }}>Enforced Behaviour Rules</h3>
        <ul className="rules-list">
          {(model.rules || []).map((r) => (
            <li key={r.id}>
              <strong>{r.title}</strong> ({r.condition}): {r.behaviour}
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
