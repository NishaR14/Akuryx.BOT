import React, { useState } from "react";
import { useLanguage } from "../context/LanguageContext";
import ApprovalCard from "./ApprovalCard";
import ContentPreview from "./ContentPreview";

export default function MessageStream({
  messages = [],
  actions = [],
  escalation = null,
  onApprove,
  onEdit,
  onReject,
  onWhy,
  onSteer,
  onUiSignal,
  autoExpandWhy = false,
  showQuickSteerChips = false,
  busy = false,
}) {
  const { t } = useLanguage();
  const [steerText, setSteerText] = useState("");

  const pendingActions = actions.filter(
    (a) => a.status === "proposed" && !a.stale
  );
  const recentClosed = actions.filter((a) =>
    ["rejected", "cancelled", "stale"].includes(a.status)
  );

  async function handleSteerSubmit(e) {
    e.preventDefault();
    if (!steerText.trim()) return;
    const text = steerText.trim();
    setSteerText("");
    await onSteer(text);
  }

  return (
    <section className="panel console-col console-middle" aria-label="Communication and Control">
      <div className="panel-header">
        <span className="panel-eyebrow">{t("console.commTitle")}</span>
        <span className="pending-count">
          {pendingActions.length}/3 {t("console.pending")}
        </span>
      </div>

      {escalation && (
        <div className="escalation-banner" role="alert">
          <strong>User Decision Needed:</strong> {escalation.reason}
          <div className="positions-grid">
            <div>
              <strong>Research:</strong> {escalation.positions?.research}
            </div>
            <div>
              <strong>Developer:</strong> {escalation.positions?.developer}
            </div>
          </div>
        </div>
      )}

      <div className="stream-scroll" aria-live="polite">
        {messages.length === 0 && pendingActions.length === 0 && (
          <p className="empty-hint">{t("console.emptyHint")}</p>
        )}

        {messages.map((m) => (
          <div key={m.id} className={`msg-bubble msg-${m.from}`}>
            <div className="msg-head">
              <div className="msg-author-row">
                <span className={`msg-avatar ${m.from}`} aria-hidden="true">
                  {m.from === "research" ? "R" : m.from === "developer" ? "D" : "U"}
                </span>
                <div>
                  <strong>
                    {m.from === "research"
                      ? t("console.researchAgent")
                      : m.from === "developer"
                        ? t("console.developerAgent")
                        : m.from === "user"
                          ? t("console.youSteering")
                          : m.from}
                  </strong>
                  <div className="msg-tag-line">
                    <span className="msg-type-label">{(m.type || "message").toUpperCase()}</span>
                    <span className="msg-route">&rarr; {m.to}</span>
                  </div>
                </div>
              </div>
            </div>
            {m.reason && (
              <p className="msg-summary">{m.reason}</p>
            )}
            <ContentPreview content={m.content} />
            <div className="msg-foot">
              <span>{t("console.estConfidence")} {Math.round((m.confidence || 0) * 100)}%</span>
              {m.approvalId && <span>{t("console.approval")} {m.approvalId.slice(0, 10)}</span>}
              {m.userEdited && <span>{t("console.editedByUser")}</span>}
            </div>
          </div>
        ))}

        {pendingActions.map((act) => (
          <ApprovalCard
            key={act.id}
            action={act}
            onApprove={onApprove}
            onEdit={onEdit}
            onReject={onReject}
            onWhy={onWhy}
            onUiSignal={onUiSignal}
            autoExpandWhy={autoExpandWhy}
            busy={busy}
          />
        ))}

        {recentClosed.length > 0 && (
          <details className="closed-actions">
            <summary>
              {t("console.closedProposals")} ({recentClosed.length})
            </summary>
            {recentClosed.map((act) => (
              <div key={act.id} className="closed-item">
                <span>
                  [{act.status.toUpperCase()}] {act.agent} &middot; {act.actionType}
                </span>
                {act.rejectionReason && (
                  <small>Reason: {act.rejectionReason}</small>
                )}
                {act.staleReason && <small>{act.staleReason}</small>}
              </div>
            ))}
          </details>
        )}
      </div>

      <form className="steer-box" onSubmit={handleSteerSubmit}>
        {showQuickSteerChips && (
          <div className="quick-steer-row" aria-label="Quick steering suggestions">
            {[
              "Proceed with a clean responsive HTML/CSS page",
              "Include a Hero, Features, and Contact section",
              "Use verified sources only and keep it concise",
            ].map((chip) => (
              <button
                key={chip}
                type="button"
                className="quick-chip"
                onClick={() => setSteerText(chip)}
              >
                {chip}
              </button>
            ))}
          </div>
        )}
        <label htmlFor="steer-input" className="steer-box-label">
          {t("console.steerLabel")}
        </label>
        <div className="steer-box-row">
          <input
            id="steer-input"
            type="text"
            className="steer-box-input"
            value={steerText}
            onChange={(e) => setSteerText(e.target.value)}
            placeholder={t("console.steerPlaceholder")}
          />
          <button
            type="submit"
            className="btn btn-cyan"
            disabled={!steerText.trim()}
            aria-label="Send steering message"
          >
            {t("console.steerBtn")}
          </button>
        </div>
      </form>
    </section>
  );
}
