import React, { useState } from "react";

export default function RatingFormsModal({
  open,
  onClose,
  onSubmit,
  defaultParticipantCode = "",
  isTestMode = false,
}) {
  const [participantCode, setParticipantCode] = useState(defaultParticipantCode);
  const [consent, setConsent] = useState(true);
  const [trust, setTrust] = useState(5);
  const [perceivedControl, setPerceivedControl] = useState(5);
  const [nasaTlx, setNasaTlx] = useState(35);
  const [notes, setNotes] = useState("");
  const [debrief, setDebrief] = useState(null);
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  if (!open) return null;

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    if (isTestMode && !consent) {
      setError("Informed consent is required in Test Mode.");
      return;
    }
    setSubmitting(true);
    try {
      const res = await onSubmit({
        participantCode: participantCode.trim(),
        consent,
        trust: Number(trust),
        perceivedControl: Number(perceivedControl),
        nasaTlx: Number(nasaTlx),
        notes,
      });
      if (res?.debrief) {
        setDebrief(res.debrief);
      } else {
        onClose();
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="rating-modal-title"
    >
      <div className="panel panel-glow modal-card">
        <div className="modal-header">
          <h2 id="rating-modal-title" style={{ margin: 0 }}>
            {debrief ? "Test Mode Debrief" : "Post-Task Evaluation Ratings"}
          </h2>
          <button type="button" className="btn btn-ghost" onClick={onClose}>
            Close
          </button>
        </div>

        {debrief ? (
          <div>
            <p className="alert-success">
              Ratings saved! Below are the 3 planted errors for{" "}
              <strong>{debrief.taskTitle}</strong> vs. the verified fact sheet:
            </p>
            <ul className="rules-list">
              {debrief.plantedErrors.map((err) => {
                const wasCaught = debrief.caughtErrors.some(
                  (c) => c.errorId === err.id
                );
                return (
                  <li key={err.id} style={{ marginBottom: 8 }}>
                    <strong>[{wasCaught ? "CAUGHT" : "MISSED"}]</strong>{" "}
                    {err.category}: <em>{err.injectedClaim}</em> &rarr; Truth:{" "}
                    <code>{err.expectedTruth}</code>
                  </li>
                );
              })}
            </ul>
          </div>
        ) : (
          <form onSubmit={handleSubmit}>
            {error && (
              <div className="alert-error" role="alert">
                {error}
              </div>
            )}

            <div className="form-field">
              <label htmlFor="rating-pcode">Participant Code (never use real name)</label>
              <input
                id="rating-pcode"
                type="text"
                className="form-input"
                value={participantCode}
                onChange={(e) => setParticipantCode(e.target.value)}
                placeholder="e.g. P01"
              />
            </div>

            {isTestMode && (
              <div className="form-field">
                <label style={{ display: "flex", gap: 8, alignItems: "center" }}>
                  <input
                    type="checkbox"
                    checked={consent}
                    onChange={(e) => setConsent(e.target.checked)}
                  />
                  I consent to anonymous logging of my session under my participant code.
                </label>
              </div>
            )}

            <div className="form-field">
              <label htmlFor="rating-trust">Trust in output (1 = Low, 7 = High): {trust}</label>
              <input
                id="rating-trust"
                type="range"
                min="1"
                max="7"
                value={trust}
                onChange={(e) => setTrust(e.target.value)}
              />
            </div>

            <div className="form-field">
              <label htmlFor="rating-control">
                Perceived control (1 = Low, 7 = High): {perceivedControl}
              </label>
              <input
                id="rating-control"
                type="range"
                min="1"
                max="7"
                value={perceivedControl}
                onChange={(e) => setPerceivedControl(e.target.value)}
              />
            </div>

            <div className="form-field">
              <label htmlFor="rating-tlx">
                NASA-TLX Workload (0 = Effortless, 100 = Extreme): {nasaTlx}
              </label>
              <input
                id="rating-tlx"
                type="range"
                min="0"
                max="100"
                value={nasaTlx}
                onChange={(e) => setNasaTlx(e.target.value)}
              />
            </div>

            <div className="form-field">
              <label htmlFor="rating-notes">Optional notes</label>
              <textarea
                id="rating-notes"
                className="form-input"
                rows={3}
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
              />
            </div>

            <button type="submit" className="btn btn-primary" disabled={submitting}>
              {submitting ? "Saving..." : "Submit Ratings"}
            </button>
          </form>
        )}
      </div>
    </div>
  );
}
