import React, { useState } from "react";

/**
 * Render structured agent message/proposal payloads cleanly as human-readable prose,
 * checklists, or code — with an optional Raw JSON toggle for full transparency.
 */
export default function ContentPreview({ content, onJsonToggle }) {
  const [showRaw, setShowRaw] = useState(false);

  if (content === null || content === undefined) return null;
  if (typeof content === "string") {
    return <div className="clean-prose">{content}</div>;
  }

  const obj = typeof content === "object" ? content : { value: String(content) };
  const steps = Array.isArray(obj.steps) ? obj.steps : null;
  const mainText =
    obj.question ||
    obj.answer ||
    obj.summary ||
    obj.brief ||
    obj.review ||
    obj.message ||
    (typeof obj.content === "string" ? obj.content : null);

  const hasCodeFile = typeof obj.path === "string" && typeof obj.content === "string";
  const hasFindings = Array.isArray(obj.findings) && obj.findings.length > 0;
  const hasRequirements = Array.isArray(obj.requirements) && obj.requirements.length > 0;

  return (
    <div className="structured-preview">
      {!showRaw ? (
        <>
          {mainText && <p className="clean-prose">{mainText}</p>}

          {steps && (
            <div className="plan-checklist-box">
              <div className="plan-checklist-title">PROPOSED PLAN</div>
              <ul className="plan-checklist">
                {steps.map((step, i) => (
                  <li key={i}>
                    <span className="check-box-icon" aria-hidden="true">&#9744;</span>
                    <span>{typeof step === "string" ? step : JSON.stringify(step)}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {hasRequirements && (
            <ul className="plan-checklist" style={{ marginTop: 6 }}>
              {obj.requirements.map((req, i) => (
                <li key={i}>
                  <span className="check-box-icon" aria-hidden="true">&bull;</span>
                  <span>{typeof req === "string" ? req : JSON.stringify(req)}</span>
                </li>
              ))}
            </ul>
          )}

          {hasCodeFile && (
            <div className="plan-checklist-box">
              <div className="plan-checklist-title">FILE: {obj.path}</div>
              <pre className="msg-body" style={{ margin: "6px 0 0" }}>
                {obj.content}
              </pre>
            </div>
          )}

          {hasFindings && (
            <ul className="plan-checklist" style={{ marginTop: 6 }}>
              {obj.findings.map((f, i) => (
                <li key={i}>
                  <span>
                    {f.claim}{" "}
                    {!f.verified && <span className="unverified-pill">unverified</span>}
                  </span>
                </li>
              ))}
            </ul>
          )}

          {!mainText && !steps && !hasCodeFile && !hasFindings && !hasRequirements && (
            <div className="kv-list">
              {Object.entries(obj)
                .filter(([k]) => !["from", "to", "type"].includes(k))
                .map(([k, v]) => (
                  <div key={k} className="kv-row">
                    <strong>{k}:</strong>{" "}
                    <span>{Array.isArray(v) ? v.join(", ") : typeof v === "object" ? JSON.stringify(v) : String(v)}</span>
                  </div>
                ))}
            </div>
          )}
        </>
      ) : (
        <pre className="msg-body">{JSON.stringify(obj, null, 2)}</pre>
      )}

      <button
        type="button"
        className="raw-toggle-btn"
        onClick={() => {
          onJsonToggle?.();
          setShowRaw((r) => !r);
        }}
      >
        {showRaw ? "Formatted view" : "View exact JSON"}
      </button>
    </div>
  );
}
