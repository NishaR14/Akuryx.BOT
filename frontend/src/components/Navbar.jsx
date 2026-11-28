import React from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { useLanguage } from "../context/LanguageContext";

export default function Navbar() {
  const { user, logout } = useAuth();
  const { lang, setLang, t } = useLanguage();
  const navigate = useNavigate();

  async function handleLogout() {
    await logout();
    navigate("/login");
  }

  return (
    <header className="navbar" role="banner">
      <Link to="/" className="brand-link" aria-label="Akyrux.BoT home">
        <span className="brand-mark" aria-hidden="true">A</span>
        <span>Akyrux.BoT</span>
      </Link>

      <nav className="nav-actions" aria-label="Main navigation">
        <select
          aria-label="Language selector"
          className="form-input"
          style={{ width: 132, padding: "6px 10px", fontSize: "0.84rem" }}
          value={lang}
          onChange={(e) => setLang(e.target.value)}
        >
          <option value="en">English</option>
          <option value="kn">ಕನ್ನಡ (KN)</option>
          <option value="hi">हिन्दी (HI)</option>
        </select>

        {user ? (
          <>
            <Link to="/history" className="btn btn-ghost">
              {t("nav.history")}
            </Link>
            <Link to="/console" className="btn btn-cyan">
              {t("nav.console")}
            </Link>
            <button type="button" onClick={handleLogout} className="btn btn-ghost">
              {t("nav.logout")}
            </button>
          </>
        ) : (
          <>
            <Link to="/login" className="btn btn-ghost">
              {t("nav.login")}
            </Link>
            <Link to="/signup" className="btn btn-primary">
              {t("nav.signup")}
            </Link>
          </>
        )}
      </nav>
    </header>
  );
}
