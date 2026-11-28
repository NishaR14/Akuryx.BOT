import React from "react";

export default function ErrorBanner({ error, onRetry, onDismiss }) {
  if (!error) return null;
  const message = typeof error === "string" ? error : error.message;
  const isRateLimit = typeof error === "object" && error.isRateLimit;

  return (
    <div className="error-banner" role="alert">
      <div>
        <strong>{isRateLimit ? "Gemini Rate Limit Reached: " : "Agent Error: "}</strong>
        <span>{message}</span>
      </div>
      <div className="card-actions">
        {onRetry && (
          <button type="button" className="btn btn-cyan" onClick={onRetry}>
            Retry
          </button>
        )}
        {onDismiss && (
          <button type="button" className="btn btn-ghost" onClick={onDismiss}>
            Dismiss
          </button>
        )}
      </div>
    </div>
  );
}
