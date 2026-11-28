import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { useLanguage } from "../context/LanguageContext";
import { apiFetch } from "../services/api";

export default function HistoryPage() {
  const { getIdToken } = useAuth();
  const { t } = useLanguage();
  const [projects, setProjects] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [confirmDeleteId, setConfirmDeleteId] = useState(null);
  const [deletingId, setDeletingId] = useState(null);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      try {
        const token = await getIdToken();
        const data = await apiFetch("/api/projects", { token });
        if (!cancelled) setProjects(data.projects || []);
      } catch (err) {
        if (!cancelled) setError(err.message);
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    load();
    return () => {
      cancelled = true;
    };
  }, []);

  async function handleDelete(projectId) {
    setError("");
    setDeletingId(projectId);
    try {
      const token = await getIdToken();
      await apiFetch(`/api/projects/${projectId}`, {
        method: "DELETE",
        token,
      });
      setProjects((prev) => prev.filter((p) => p.id !== projectId));
      setConfirmDeleteId(null);
    } catch (err) {
      setError(err.message);
    } finally {
      setDeletingId(null);
    }
  }

  return (
    <main className="page-container">
      <div className="history-head">
        <div>
          <h1 style={{ margin: 0 }}>{t("history.title")}</h1>
          <p style={{ color: "var(--text-secondary)", marginTop: 4 }}>
            {t("history.subtitle")}
          </p>
        </div>
        <Link to="/console" className="btn btn-primary">
          {t("history.new")}
        </Link>
      </div>

      {error && (
        <div className="alert-error" role="alert">
          {error}
        </div>
      )}

      {loading ? (
        <div className="panel" style={{ padding: 24 }}>
          {t("history.loading")}
        </div>
      ) : projects.length === 0 ? (
        <div className="panel" style={{ padding: 28 }}>
          <p className="empty-hint" style={{ marginTop: 0 }}>
            {t("history.empty")}
          </p>
          <Link to="/console" className="btn btn-cyan">
            {t("landing.cta")}
          </Link>
        </div>
      ) : (
        <div className="history-grid">
          {projects.map((p) => {
            const modeLabel =
              p.mode === "akyrux"
                ? t("console.modeAkyrux")
                : p.mode === "baseline"
                  ? t("console.modeBaseline")
                  : p.mode === "test_akyrux"
                    ? t("console.modeTestAkyrux")
                    : p.mode === "test_baseline"
                      ? t("console.modeTestBaseline")
                      : p.mode;
            const statusLabel = t(`console.status.${p.status}`) !== `console.status.${p.status}`
              ? t(`console.status.${p.status}`)
              : p.status;
            return (
              <article key={p.id} className="panel history-card">
                <div className="approval-head">
                  <span className="action-type-pill">{modeLabel}</span>
                  <span className="round-pill">{statusLabel}</span>
                </div>
                <h2 className="history-title">{p.title}</h2>
                <p className="history-goal">{p.goal}</p>
                <div className="history-foot">
                  <small>
                    {t("history.rounds")}: {p.roundCount || 0}/6 &middot;{" "}
                    {p.updatedAt ? new Date(p.updatedAt).toLocaleString() : ""}
                  </small>
                <div className="card-actions" style={{ marginTop: 0 }}>
                  <Link to={`/console/${p.id}`} className="btn btn-cyan">
                    {t("history.reopen")}
                  </Link>
                  {confirmDeleteId === p.id ? (
                    <>
                      <button
                        type="button"
                        className="btn btn-danger"
                        disabled={deletingId === p.id}
                        onClick={() => handleDelete(p.id)}
                      >
                        {deletingId === p.id ? "..." : t("history.confirm")}
                      </button>
                      <button
                        type="button"
                        className="btn btn-ghost"
                        disabled={deletingId === p.id}
                        onClick={() => setConfirmDeleteId(null)}
                      >
                        {t("history.cancel")}
                      </button>
                    </>
                  ) : (
                    <button
                      type="button"
                      className="btn btn-danger"
                      onClick={() => setConfirmDeleteId(p.id)}
                    >
                      {t("history.delete")}
                    </button>
                  )}
                </div>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </main>
  );
}
