import React, { useState } from "react";
import { useLanguage } from "../context/LanguageContext";

export default function KnowledgeTab({
  actions = [],
  userSources = [],
  onSaveUserSources,
}) {
  const { t } = useLanguage();
  const [sourceDraft, setSourceDraft] = useState("");

  const executed = actions.filter((a) => a.status === "executed");
  const findings = executed.flatMap((a) =>
    (a.findings || []).map((f) => ({
      ...f,
      agent: a.agent,
      approvalId: a.approvalId,
      userEdited: a.userEdited,
      sourceOrigin: a.sourceOrigin || (f.verified ? "google_search_grounding" : "model_knowledge_unverified"),
      timestamp: a.executedAt || a.createdAt,
    }))
  );
  const assumptions = executed.flatMap((a) =>
    (a.assumptions || []).map((text) => ({
      text,
      agent: a.agent,
      approvalId: a.approvalId,
      timestamp: a.executedAt || a.createdAt,
    }))
  );
  const sources = Array.from(
    new Set([
      ...userSources,
      ...executed.flatMap((a) => a.sources || []),
    ])
  );

  async function handleAddSource(e) {
    e.preventDefault();
    if (!sourceDraft.trim()) return;
    const next = [...userSources, sourceDraft.trim()];
    setSourceDraft("");
    await onSaveUserSources(next);
  }

  return (
    <div className="tab-body">
      <div className="subpanel">
        <strong>{t("knowledge.userSources")}</strong>
        <form onSubmit={handleAddSource} className="steer-bar" style={{ marginTop: 8 }}>
          <input
            type="text"
            className="form-input"
            value={sourceDraft}
            onChange={(e) => setSourceDraft(e.target.value)}
            placeholder={t("knowledge.sourcePlaceholder")}
          />
          <button type="submit" className="btn btn-ghost">
            {t("knowledge.add")}
          </button>
        </form>
        {sources.length > 0 ? (
          <ul className="knowledge-list">
            {sources.map((s, i) => (
              <li key={i}>
                {/^https?:\/\//i.test(s) ? (
                  <a href={s} target="_blank" rel="noopener noreferrer">
                    {s}
                  </a>
                ) : (
                  s
                )}
              </li>
            ))}
          </ul>
        ) : (
          <p className="empty-hint">{t("knowledge.noSources")}</p>
        )}
      </div>

      <div className="subpanel" style={{ marginTop: 12 }}>
        <strong>{t("knowledge.findings")}</strong>
        {findings.length === 0 ? (
          <p className="empty-hint">{t("knowledge.noFindings")}</p>
        ) : (
          <ul className="knowledge-list">
            {findings.map((f, idx) => (
              <li key={idx}>
                <div>
                  {f.claim}{" "}
                  {!f.verified && (
                    <span className="unverified-pill">{t("knowledge.unverified")}</span>
                  )}
                </div>
                <small className="provenance-line">
                  Origin:{" "}
                  {f.sourceOrigin === "google_search_grounding"
                    ? "Google Search Grounding"
                    : f.sourceOrigin === "user_provided_sources"
                    ? "User-Provided Source"
                    : "Model Knowledge (Unverified)"}{" "}
                  &middot; Agent: {f.agent} &middot; Approval: {f.approvalId?.slice(0, 10)}
                  {f.source ? (
                    <>
                      {" "}
                      &middot; Source:{" "}
                      {/^https?:\/\//i.test(f.source) ? (
                        <a href={f.source} target="_blank" rel="noopener noreferrer">
                          {f.source}
                        </a>
                      ) : (
                        f.source
                      )}
                    </>
                  ) : (
                    ""
                  )}
                  {f.userEdited ? " · User edited" : ""}
                </small>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="subpanel" style={{ marginTop: 12 }}>
        <strong>{t("knowledge.assumptions")}</strong>
        {assumptions.length === 0 ? (
          <p className="empty-hint">{t("knowledge.noAssumptions")}</p>
        ) : (
          <ul className="knowledge-list">
            {assumptions.map((a, idx) => (
              <li key={idx}>
                <div>{a.text}</div>
                <small className="provenance-line">
                  Agent: {a.agent} &middot; Approval: {a.approvalId?.slice(0, 10)}
                </small>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
