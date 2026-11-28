import React, { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { mapAuthError, useAuth } from "../context/AuthContext";
import { useLanguage } from "../context/LanguageContext";

export default function LoginPage() {
  const { login, resetPassword } = useAuth();
  const { t } = useLanguage();
  const navigate = useNavigate();
  const location = useLocation();
  const redirectTo = location.state?.from?.pathname
    ? `${location.state.from.pathname}${location.state.from.search || ""}`
    : "/console";

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [info, setInfo] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    setInfo("");

    if (!email.trim() || !password) {
      setError("Please enter both your email and password.");
      return;
    }

    setSubmitting(true);
    try {
      await login({ email: email.trim(), password });
      navigate(redirectTo, { replace: true });
    } catch (err) {
      setError(mapAuthError(err));
    } finally {
      setSubmitting(false);
    }
  }

  async function handleForgotPassword() {
    setError("");
    setInfo("");
    if (!email.trim()) {
      setError("Enter your email above first, then click Forgot password.");
      return;
    }
    setSubmitting(true);
    try {
      await resetPassword(email.trim());
      setInfo("Password reset email sent. Check your inbox.");
    } catch (err) {
      setError(mapAuthError(err));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="auth-page">
      <section className="panel panel-glow auth-card" aria-labelledby="login-heading">
        <h1 id="login-heading" className="auth-title">
          {t("login.title")}
        </h1>
        <p className="auth-subtitle">{t("login.subtitle")}</p>

        {error && (
          <div className="alert-error" role="alert">
            {error}
          </div>
        )}
        {info && (
          <div className="alert-success" role="status">
            {info}
          </div>
        )}

        <form onSubmit={handleSubmit} noValidate>
          <div className="form-field">
            <label htmlFor="login-email">{t("login.email")}</label>
            <input
              id="login-email"
              type="email"
              className="form-input"
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@example.com"
              required
            />
          </div>

          <div className="form-field">
            <label htmlFor="login-password">{t("login.password")}</label>
            <input
              id="login-password"
              type="password"
              className="form-input"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••"
              required
            />
          </div>

          <button
            type="submit"
            className="btn btn-primary"
            style={{ width: "100%" }}
            disabled={submitting}
          >
            {submitting ? t("login.signingIn") : t("login.submit")}
          </button>
        </form>

        <div className="auth-footer">
          <button
            type="button"
            onClick={handleForgotPassword}
            className="btn btn-ghost"
            style={{ padding: "6px 10px", fontSize: "0.84rem" }}
            disabled={submitting}
          >
            {t("login.forgot")}
          </button>
          <span>
            {t("login.newHere")} <Link to="/signup" state={location.state}>{t("nav.signup")}</Link>
          </span>
        </div>
      </section>
    </main>
  );
}
