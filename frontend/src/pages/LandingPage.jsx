import React from "react";
import { useNavigate } from "react-router-dom";
import { useLanguage } from "../context/LanguageContext";

const WORKFLOW_CARDS = [
  {
    id: "market-analysis",
    titleKey: "wf.market.title",
    descKey: "wf.market.desc",
    prefillGoal:
      "Conduct a structured market analysis for an AI-assisted campus event planning tool, separating verified facts from assumptions.",
  },
  {
    id: "software-development",
    titleKey: "wf.dev.title",
    descKey: "wf.dev.desc",
    prefillGoal:
      "Plan and build a responsive one-page web application with clear requirements, clean HTML/CSS/JS, and inline documentation.",
  },
  {
    id: "content-strategy",
    titleKey: "wf.content.title",
    descKey: "wf.content.desc",
    prefillGoal:
      "Design a launch content strategy and landing page copy with explicit audience assumptions and source attribution.",
  },
  {
    id: "cybersecurity-review",
    titleKey: "wf.sec.title",
    descKey: "wf.sec.desc",
    prefillGoal:
      "Perform a permissioned cybersecurity review checklist for a client-server web app covering auth tokens, rules, and iframe sandboxing.",
  },
];

export default function LandingPage() {
  const navigate = useNavigate();
  const { t } = useLanguage();

  function launchWithGoal(goal = "") {
    navigate("/console", { state: goal ? { prefillGoal: goal } : undefined });
  }

  return (
    <main className="page-container landing-page">
      <section className="panel panel-glow hero-panel" aria-labelledby="hero-headline">
        <div className="hero-copy">
          <h1 id="hero-headline" className="hero-title">
            Akyrux.BoT
          </h1>
          <p className="hero-subtitle">{t("landing.subtitle")}</p>
          <div className="hero-cta-row">
            <button
              type="button"
              className="btn btn-primary hero-cta"
              onClick={() => launchWithGoal("")}
            >
              {t("landing.cta")}
            </button>
          </div>
        </div>

        <div className="hero-graphic" aria-label="Two connected agents illustration">
          <svg
            viewBox="0 0 420 230"
            className="two-agent-svg"
            role="img"
            aria-label="Research Agent connected to Developer Agent"
          >
            <defs>
              <linearGradient id="bridgeGrad" x1="0%" y1="0%" x2="100%" y2="0%">
                <stop offset="0%" stopColor="#22d3ee" />
                <stop offset="100%" stopColor="#a855f7" />
              </linearGradient>
              <filter id="glowCyan">
                <feGaussianBlur stdDeviation="4" result="blur" />
                <feMerge>
                  <feMergeNode in="blur" />
                  <feMergeNode in="SourceGraphic" />
                </feMerge>
              </filter>
            </defs>

            {/* Connecting animated lines between ONLY two agents */}
            <line
              x1="108"
              y1="115"
              x2="312"
              y2="115"
              stroke="rgba(148,163,184,0.22)"
              strokeWidth="2"
            />
            <line
              x1="108"
              y1="115"
              x2="312"
              y2="115"
              stroke="url(#bridgeGrad)"
              strokeWidth="3.5"
              strokeDasharray="10 10"
              className="hero-bridge-pulse"
            />
            <circle cx="210" cy="115" r="7" fill="#38bdf8" filter="url(#glowCyan)" />

            {/* Node 1: Research Agent */}
            <g transform="translate(88, 115)">
              <circle
                r="46"
                fill="rgba(10,16,32,0.95)"
                stroke="#22d3ee"
                strokeWidth="2.5"
                filter="url(#glowCyan)"
              />
              <text
                x="0"
                y="5"
                textAnchor="middle"
                fill="#22d3ee"
                fontWeight="800"
                fontSize="18"
              >
                R
              </text>
              <text
                x="0"
                y="72"
                textAnchor="middle"
                fill="#e2e8f0"
                fontWeight="700"
                fontSize="12"
              >
                RESEARCH AGENT
              </text>
            </g>

            {/* Node 2: Developer Agent */}
            <g transform="translate(332, 115)">
              <circle
                r="46"
                fill="rgba(10,16,32,0.95)"
                stroke="#a855f7"
                strokeWidth="2.5"
                filter="url(#glowCyan)"
              />
              <text
                x="0"
                y="5"
                textAnchor="middle"
                fill="#d8b4fe"
                fontWeight="800"
                fontSize="18"
              >
                D
              </text>
              <text
                x="0"
                y="72"
                textAnchor="middle"
                fill="#e2e8f0"
                fontWeight="700"
                fontSize="12"
              >
                DEVELOPER AGENT
              </text>
            </g>
          </svg>
        </div>
      </section>

      <section className="workflows-section" aria-labelledby="workflows-heading">
        <h2 id="workflows-heading" className="section-heading">
          {t("landing.workflows")}
        </h2>
        <div className="workflow-grid">
          {WORKFLOW_CARDS.map((card) => (
            <button
              key={card.id}
              type="button"
              className="panel workflow-card"
              onClick={() => launchWithGoal(card.prefillGoal)}
            >
              <span className="workflow-title">{t(card.titleKey)}</span>
              <span className="workflow-desc">{t(card.descKey)}</span>
              <span className="workflow-cta">{t("landing.prefill")}</span>
            </button>
          ))}
        </div>
      </section>
    </main>
  );
}
