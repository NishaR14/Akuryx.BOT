import React, { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { mapAuthError, useAuth } from "../context/AuthContext";
import { useLanguage } from "../context/LanguageContext";

export default function SignupPage() {
  const { signup } = useAuth();
  const { t } = useLanguage();
  const navigate = useNavigate();
  const location = useLocation();
  const redirectTo = location.state?.from?.pathname
    ? `${location.state.from.pathname}${location.state.from.search || ""}`
    : "/console";

  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");

    if (!name.trim()) {
      setError("Full name is required.");
      return;
    }
    if (!email.trim() || !email.includes("@")) {
      setError("Please enter a valid email address.");
      return;
    }
    if (password.length < 6) {
      setError("Password is too weak. Use at least 6 characters.");
      return;
    }
    if (password !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }

    setSubmitting(true);
    try {
      await signup({ name: name.trim(), email: email.trim(), password });
      navigate(redirectTo, { replace: true });
    } catch (err) {
      setError(mapAuthError(err));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="auth-page">
      <section className="panel panel-glow auth-card" aria-labelledby="signup-heading">
        <h1 id="signup-heading" className="auth-title">
          {t("signup.title")}
        </h1>
        <p className="auth-subtitle">{t("signup.subtitle")}</p>

        {error && (
          <div className="alert-error" role="alert">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} noValidate>
          <div className="form-field">
            <label htmlFor="signup-name">{t("signup.name")}</label>
            <input
              id="signup-name"
              type="text"
              className="form-input"
              autoComplete="name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder={t("signup.name")}
              required
            />
          </div>

          <div className="form-field">
            <label htmlFor="signup-email">{t("login.email")}</label>
            <input
              id="signup-email"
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
            <label htmlFor="signup-password">{t("login.password")}</label>
            <input
              id="signup-password"
              type="password"
              className="form-input"
              autoComplete="new-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••"
              required
            />
          </div>

          <div className="form-field">
            <label htmlFor="signup-confirm">{t("signup.confirm")}</label>
            <input
              id="signup-confirm"
              type="password"
              className="form-input"
              autoComplete="new-password"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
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
            {submitting ? t("signup.creating") : t("signup.submit")}
          </button>
        </form>

        <div className="auth-footer">
          <span>
            {t("signup.haveAccount")}{" "}
            <Link to="/login" state={location.state}>
              {t("nav.login")}
            </Link>
          </span>
        </div>
      </section>
    </main>
  );
}
