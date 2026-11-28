import React from "react";
import { useLanguage } from "../context/LanguageContext";

const STATUS_LABELS = {
  idle: "Idle",
  thinking: "Thinking...",
  waiting_for_approval: "Waiting for approval",
  executing: "Executing...",
  paused: "Paused",
  stopped: "Stopped",
  error: "Error (state kept)",
};

export default function AgentGraph({
  agentStates = { research: "idle", developer: "idle" },
  roundCount = 0,
  maxRounds = 6,
  paused = false,
  stopped = false,
  isCommunicating = false,
  onPause,
  onStep,
  onStop,
  onOpenBehaviourModel,
  disabled = false,
}) {
  const { t } = useLanguage();
  const researchState = agentStates.research || "idle";
  const devState = agentStates.developer || "idle";
  const activeComm =
    isCommunicating ||
    researchState === "thinking" ||
    devState === "thinking" ||
    researchState === "executing" ||
    devState === "executing";

  return (
    <aside className="panel console-col console-left" aria-label="Agents and Orchestration">
      <div className="panel-header">
        <span className="panel-eyebrow">{t("console.agentsTitle")}</span>
        <span className="round-pill" title="Agent-to-agent exchange limit">
          {roundCount}/{maxRounds} {t("console.rounds")}
        </span>
      </div>

      <div className="agent-stage" aria-live="polite">
        <div className={`agent-node agent-research state-${researchState}`}>
          <div className="agent-badge cyan" aria-hidden="true">R</div>
          <div className="agent-meta">
            <strong>{t("console.researchAgent")}</strong>
            <span className={`status-chip status-${researchState}`}>
              {t(`console.status.${researchState}`)}
            </span>
          </div>
        </div>

        <div className={`comm-link ${activeComm ? "comm-active" : ""}`} aria-hidden="true">
          <svg viewBox="0 0 120 70" className="comm-svg">
            <line x1="60" y1="6" x2="60" y2="64" className="comm-line-bg" />
            <line x1="60" y1="6" x2="60" y2="64" className="comm-line-pulse" />
            <circle cx="60" cy="35" r="5" className="comm-dot" />
          </svg>
          <span className="comm-caption">
            {activeComm ? t("console.structuredExchange") : t("console.permissionGate")}
          </span>
        </div>

        <div className={`agent-node agent-developer state-${devState}`}>
          <div className="agent-badge purple" aria-hidden="true">D</div>
          <div className="agent-meta">
            <strong>{t("console.developerAgent")}</strong>
            <span className={`status-chip status-${devState}`}>
              {t(`console.status.${devState}`)}
            </span>
          </div>
        </div>
      </div>

      <div className="controls-block">
        <div className="controls-row">
          <button
            type="button"
            className="btn btn-ghost"
            onClick={onPause}
            disabled={disabled || stopped || paused}
          >
            {t("console.pause")}
          </button>
          <button
            type="button"
            className="btn btn-cyan"
            onClick={() => onStep()}
            disabled={disabled || stopped}
          >
            {t("console.step")}
          </button>
          <button
            type="button"
            className="btn btn-danger"
            onClick={onStop}
            disabled={disabled || stopped}
          >
            {t("console.stop")}
          </button>
        </div>

        <button
          type="button"
          className="btn btn-ghost"
          style={{ width: "100%", marginTop: 8 }}
          onClick={onOpenBehaviourModel}
        >
          {t("console.behaviourModel")}
        </button>
      </div>
    </aside>
  );
}
