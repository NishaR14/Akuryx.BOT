import React, { useState } from "react";
import { useLanguage } from "../context/LanguageContext";
import ContentPreview from "./ContentPreview";

export default function ApprovalCard({
  action,
  onApprove,
  onEdit,
  onReject,
  onWhy,
  onUiSignal,
  autoExpandWhy = false,
  busy = false,
}) {
  const { t } = useLanguage();
  const [editing, setEditing] = useState(false);
  const [rejecting, setRejecting] = useState(false);
  const [whyInfo, setWhyInfo] = useState(null);
  const [mountedAt] = useState(() => Date.now());
  const [editText, setEditText] = useState(() =>
    typeof action.content === "string"
      ? action.content
      : JSON.stringify(action.content, null, 2)
  );
  const [editNote, setEditNote] = useState("");
  const [rejectReason, setRejectReason] = useState("");
  const [localError, setLocalError] = useState("");

  const isPending = action.status === "proposed" && !action.stale;

  async function handleSaveEdit() {
    setLocalError("");
    let parsed = editText;
    if (typeof action.content === "object" && action.content !== null) {
      try {
        parsed = JSON.parse(editText);
      } catch {
        setLocalError("Edited content must be valid JSON for structured actions.");
        return;
      }
    }
    await onEdit(action.id, parsed, editNote);
    setEditing(false);
  }

  async function handleConfirmReject() {
    setLocalError("");
    if (!rejectReason.trim()) {
      setLocalError("Please provide a reason so the agent can propose an alternative.");
      return;
    }
    await onReject(action.id, rejectReason.trim());
    setRejecting(false);
  }

  async function handleWhy() {
    if (whyInfo) {
      setWhyInfo(null);
      return;
    }
    onUiSignal?.("why_clicked");
    const info = await onWhy(action.id);
    setWhyInfo(info);
  }

  React.useEffect(() => {
    if (autoExpandWhy && !whyInfo && action.status === "proposed") {
      onWhy(action.id).then(setWhyInfo).catch(() => {});
    }
  }, [autoExpandWhy, action.id]);

  return (
    <article
      className={`approval-card agent-${action.agent} status-${action.status} ${action.stale ? "is-stale" : ""}`}
      aria-label={`Proposal from ${action.agent}`}
    >
      <div className="approval-head">
        <div>
          <span className={`agent-pill ${action.agent}`}>
            {action.agent === "research" ? t("console.researchAgent") : t("console.developerAgent")}
          </span>
          <span className="action-type-pill">{action.actionType}</span>
          {action.stale && <span className="stale-pill">STALE</span>}
        </div>
        <span
          className="confidence-pill"
          title="Agent's own estimate, not a verified probability"
        >
          {t("console.estConfidence")} {Math.round((action.confidence || 0) * 100)}% {t("console.agentEstimate")}
        </span>
      </div>

      {action.decisionSummary && (
        <p className="decision-summary">{action.decisionSummary}</p>
      )}

      <p className="approval-reason">
        <strong>{t("console.reason")}</strong> {action.reason}
      </p>

      {action.affectedItems?.length > 0 && (
        <p className="affected-items">
          <strong>{t("console.affected")}</strong> {action.affectedItems.join(", ")}
        </p>
      )}

      {action.sources?.length > 0 ? (
        <p className="affected-items">
          <strong>{t("console.sources")}</strong>{" "}
          {action.sources.map((src, i) => (
            <React.Fragment key={i}>
              {i > 0 && ", "}
              {/^https?:\/\//i.test(src) ? (
                <a href={src} target="_blank" rel="noopener noreferrer">
                  {src}
                </a>
              ) : (
                src
              )}
            </React.Fragment>
          ))}
        </p>
      ) : (
        action.agent === "research" && (
          <p className="affected-items">
            <strong>{t("console.sources")}</strong> {t("console.sourceOriginFallback")}
          </p>
        )
      )}

      {action.depends_on?.length > 0 && (
        <p className="affected-items">
          <strong>{t("console.dependsOn")}</strong> {action.depends_on.join(", ")}
        </p>
      )}

      {!editing ? (
        <ContentPreview
          content={action.content}
          onJsonToggle={() => onUiSignal?.("json_toggled")}
        />
      ) : (
        <div className="edit-box">
          <label htmlFor={`edit-${action.id}`}>Edit exact payload</label>
          <textarea
            id={`edit-${action.id}`}
            className="form-input"
            rows={7}
            value={editText}
            onChange={(e) => setEditText(e.target.value)}
          />
          <input
            type="text"
            className="form-input"
            placeholder="Optional note explaining your edit"
            value={editNote}
            onChange={(e) => setEditNote(e.target.value)}
            style={{ marginTop: 8 }}
          />
          <div className="card-actions" style={{ marginTop: 8 }}>
            <button
              type="button"
              className="btn btn-cyan"
              onClick={handleSaveEdit}
              disabled={busy}
            >
              {t("console.saveEdit")}
            </button>
            <button
              type="button"
              className="btn btn-ghost"
              onClick={() => {
                setEditing(false);
                onUiSignal?.("edit_abandoned");
              }}
            >
              {t("history.cancel")}
            </button>
          </div>
        </div>
      )}

      {rejecting && (
        <div className="reject-box">
          <label htmlFor={`reject-${action.id}`}>{t("console.rejectReasonLabel")}</label>
          <input
            id={`reject-${action.id}`}
            type="text"
            className="form-input"
            placeholder={t("console.rejectReasonLabel")}
            value={rejectReason}
            onChange={(e) => setRejectReason(e.target.value)}
          />
          <div className="card-actions" style={{ marginTop: 8 }}>
            <button
              type="button"
              className="btn btn-danger"
              onClick={handleConfirmReject}
              disabled={busy}
            >
              {t("console.confirmReject")}
            </button>
            <button
              type="button"
              className="btn btn-ghost"
              onClick={() => setRejecting(false)}
            >
              {t("history.cancel")}
            </button>
          </div>
        </div>
      )}

      {localError && (
        <div className="alert-error" role="alert" style={{ marginTop: 8 }}>
          {localError}
        </div>
      )}

      {whyInfo && (
        <div className="why-box">
          <p><strong>Role:</strong> {whyInfo.role}</p>
          <p><strong>Confidence note:</strong> {whyInfo.confidenceNote}</p>
          {whyInfo.sources?.length > 0 && (
            <p><strong>Sources:</strong> {whyInfo.sources.join(", ")}</p>
          )}
          {whyInfo.assumptions?.length > 0 && (
            <p><strong>Assumptions:</strong> {whyInfo.assumptions.join("; ")}</p>
          )}
        </div>
      )}

      <div className="card-actions">
        {isPending && !editing && !rejecting && (
          <>
            <button
              type="button"
              className="btn btn-cyan"
              onClick={() => {
                onUiSignal?.("decision_completed", { decisionTimeMs: Date.now() - mountedAt });
                onApprove(action.id, action.contentHash);
              }}
              disabled={busy}
            >
              {t("console.approve")}
            </button>
            <button
              type="button"
              className="btn btn-ghost"
              onClick={() => setEditing(true)}
              disabled={busy}
            >
              {t("console.edit")}
            </button>
            <button
              type="button"
              className="btn btn-danger"
              onClick={() => setRejecting(true)}
              disabled={busy}
            >
              {t("console.reject")}
            </button>
          </>
        )}
        <button
          type="button"
          className="btn btn-ghost"
          onClick={handleWhy}
        >
          {whyInfo ? t("console.hideWhy") : t("console.why")}
        </button>
      </div>
    </article>
  );
}
