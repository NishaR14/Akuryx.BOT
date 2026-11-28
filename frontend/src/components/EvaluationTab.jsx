import React from "react";
import { useLanguage } from "../context/LanguageContext";

function computeSessionGaps(metrics = []) {
  let pendingCall = null;
  let pendingBaseline = null;
  const responseGaps = [];
  const decisionGaps = [];

  for (const m of metrics) {
    const et = m.eventType;
    const ts = m.timestamp ? Date.parse(m.timestamp) : NaN;
    if (et === "gemini_proposal_call" && !Number.isNaN(ts)) {
      pendingCall = ts;
    } else if (et === "action_proposed" && !Number.isNaN(ts) && pendingCall !== null) {
      const gap = (ts - pendingCall) / 1000;
      if (gap >= 0 && gap <= 300) responseGaps.push(gap);
      pendingCall = null;
    } else if (et === "baseline_prompt_sent" && !Number.isNaN(ts)) {
      pendingBaseline = ts;
    } else if (et === "baseline_response_received") {
      const start = m.startedAt ? Date.parse(m.startedAt) : pendingBaseline;
      const end = m.completedAt ? Date.parse(m.completedAt) : ts;
      if (start && end && !Number.isNaN(start) && !Number.isNaN(end)) {
        const gap = (end - start) / 1000;
        if (gap >= 0 && gap <= 300) responseGaps.push(gap);
      }
      pendingBaseline = null;
    } else if (
      ["action_approved", "action_edited", "action_rejected"].includes(et) &&
      m.createdAt &&
      m.decidedAt
    ) {
      const gap = (Date.parse(m.decidedAt) - Date.parse(m.createdAt)) / 1000;
      if (!Number.isNaN(gap) && gap >= 0) decisionGaps.push(gap);
    }
  }

  const avg = (arr) =>
    arr.length ? `${(arr.reduce((a, b) => a + b, 0) / arr.length).toFixed(2)}s` : "—";

  return {
    avgResponse: avg(responseGaps),
    lastResponse: responseGaps.length
      ? `${responseGaps[responseGaps.length - 1].toFixed(2)}s`
      : "—",
    avgDecision: avg(decisionGaps),
  };
}

export default function EvaluationTab({
  metrics = [],
  actions = [],
  baselineComparison = null,
  timingSummary = null,
  uiCausalReport = null,
  onOpenRatingForm,
  mode = "akyrux",
}) {
  const { t } = useLanguage();
  const proposedCount = metrics.filter((m) => m.eventType === "action_proposed").length;
  const approvedCount = metrics.filter((m) => m.eventType === "action_approved").length;
  const editedCount = metrics.filter((m) => m.eventType === "action_edited").length;
  const rejectedCount = metrics.filter((m) => m.eventType === "action_rejected").length;
  const executedCount = metrics.filter((m) => m.eventType === "action_executed").length;
  const totalTokens = metrics
    .filter((m) => m.eventType === "token_usage")
    .reduce((acc, m) => acc + (m.totalTokens || 0), 0);

  const sessionGaps = computeSessionGaps(metrics);

  return (
    <div className="tab-body">
      <div className="metrics-grid">
        <div className="metric-card">
          <span>{t("eval.mode")}</span>
          <strong>{mode}</strong>
        </div>
        <div className="metric-card">
          <span>{t("eval.proposals")}</span>
          <strong>{proposedCount}</strong>
        </div>
        <div className="metric-card">
          <span>{t("eval.approvedEdited")}</span>
          <strong>{approvedCount} / {editedCount}</strong>
        </div>
        <div className="metric-card">
          <span>{t("eval.rejected")}</span>
          <strong>{rejectedCount}</strong>
        </div>
        <div className="metric-card">
          <span>{t("eval.executed")}</span>
          <strong>{executedCount}</strong>
        </div>
        <div className="metric-card">
          <span>{t("eval.tokens")}</span>
          <strong>{totalTokens}</strong>
        </div>
        <div className="metric-card">
          <span>{t("eval.avgPromptGap")}</span>
          <strong>{sessionGaps.avgResponse}</strong>
        </div>
        <div className="metric-card">
          <span>{t("eval.avgDecisionTime")}</span>
          <strong>{sessionGaps.avgDecision}</strong>
        </div>
      </div>

      <div className="subpanel" style={{ marginTop: 14 }}>
        <strong>{t("eval.timingTitle")}</strong>
        <div className="metrics-grid" style={{ marginTop: 8 }}>
          <div className="metric-card">
            <span>{t("eval.akyruxGap")}</span>
            <strong>
              {timingSummary?.akyrux ? `${timingSummary.akyrux.avgSeconds}s` : t("eval.notRunYet")}
            </strong>
            {timingSummary?.akyrux && (
              <small style={{ color: "var(--text-muted)", fontSize: "0.7rem" }}>
                n={timingSummary.akyrux.count} ({timingSummary.akyrux.minSeconds}s–{timingSummary.akyrux.maxSeconds}s)
              </small>
            )}
          </div>
          <div className="metric-card">
            <span>{t("eval.baselineGap")}</span>
            <strong>
              {timingSummary?.baseline ? `${timingSummary.baseline.avgSeconds}s` : t("eval.notRunYet")}
            </strong>
            {timingSummary?.baseline && (
              <small style={{ color: "var(--text-muted)", fontSize: "0.7rem" }}>
                n={timingSummary.baseline.count} ({timingSummary.baseline.minSeconds}s–{timingSummary.baseline.maxSeconds}s)
              </small>
            )}
          </div>
        </div>
      </div>

      <div className="subpanel" style={{ marginTop: 14 }}>
        <strong>{t("eval.uiCausalTitle")}</strong>
        {!uiCausalReport || uiCausalReport.status === "not_enough_data" ? (
          <p className="empty-hint">{t("eval.notEnoughData")}</p>
        ) : (
          <div className="metrics-grid" style={{ marginTop: 8 }}>
            <div className="metric-card">
              <span>{t("eval.staticFriction")}</span>
              <strong>{uiCausalReport.arms?.static?.medianFriction ?? "—"}</strong>
            </div>
            <div className="metric-card">
              <span>{t("eval.placeboFriction")}</span>
              <strong>{uiCausalReport.arms?.random_placebo?.medianFriction ?? "—"}</strong>
            </div>
            <div className="metric-card">
              <span>{t("eval.adaptiveFriction")}</span>
              <strong>{uiCausalReport.arms?.adaptive?.medianFriction ?? "—"}</strong>
            </div>
            <div className="metric-card">
              <span>{t("eval.causalImprovement")}</span>
              <strong>
                {uiCausalReport.improvedOverStatic ? "Yes" : "—"}
              </strong>
            </div>
          </div>
        )}
      </div>

      <div className="subpanel" style={{ marginTop: 14 }}>
        <strong>{t("eval.baselineComparison")}</strong>
        {!baselineComparison || !baselineComparison.hasEnoughData ? (
          <p className="empty-hint" data-testid="not-enough-data">
            {t("eval.notEnoughData")}
          </p>
        ) : (
          <div className="comparison-stats">
            <p>Sample size (paired): {baselineComparison.n}</p>
            <p>
              Median planted-error catch diff:{" "}
              {baselineComparison.medianErrorCatchDiffPp} pp
            </p>
            <p>
              Median NASA-TLX diff: {baselineComparison.medianTlxDiff}
            </p>
          </div>
        )}
      </div>

      {onOpenRatingForm && (
        <button
          type="button"
          className="btn btn-purple"
          style={{ width: "100%", marginTop: 12 }}
          onClick={onOpenRatingForm}
        >
          {t("eval.submitRatings")}
        </button>
      )}

      <div className="subpanel" style={{ marginTop: 12 }}>
        <strong>{t("eval.activityLog")} ({metrics.length}, {actions.length})</strong>
        <ul className="activity-log">
          {metrics.slice(-12).reverse().map((m) => (
            <li key={m.id}>
              <code>{m.eventType}</code>
              {m.agent ? ` (${m.agent})` : ""}
              {m.totalTokens ? ` · ${m.totalTokens} tok` : ""}
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
