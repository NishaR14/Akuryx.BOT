import React, { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { useLanguage } from "../context/LanguageContext";
import { apiFetch } from "../services/api";
import { subscribeProjectStream } from "../services/sseClient";
import AgentGraph from "../components/AgentGraph";
import BehaviourModelModal from "../components/BehaviourModelModal";
import DeliverableTab from "../components/DeliverableTab";
import ErrorBanner from "../components/ErrorBanner";
import EvaluationTab from "../components/EvaluationTab";
import KnowledgeTab from "../components/KnowledgeTab";
import MessageStream from "../components/MessageStream";
import RatingFormsModal from "../components/RatingFormsModal";

export default function ConsolePage() {
  const { projectId: routeProjectId } = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  const { getIdToken } = useAuth();
  const { t } = useLanguage();

  const initialGoal = location.state?.prefillGoal || "";
  const [goalInput, setGoalInput] = useState(initialGoal);
  const [mode, setMode] = useState("akyrux");
  const [taskId, setTaskId] = useState("task_a");
  const [participantCode, setParticipantCode] = useState("");
  const [consent, setConsent] = useState(false);
  const [studyTasks, setStudyTasks] = useState({});

  const [project, setProject] = useState(null);
  const [runtime, setRuntime] = useState({
    paused: false,
    stopped: false,
    agentStates: { research: "idle", developer: "idle" },
    lastError: null,
    disagreement: null,
  });
  const [messages, setMessages] = useState([]);
  const [actions, setActions] = useState([]);
  const [files, setFiles] = useState([]);
  const [metrics, setMetrics] = useState([]);
  const [baselineComparison, setBaselineComparison] = useState(null);
  const [timingSummary, setTimingSummary] = useState(null);
  const [uiCausalReport, setUiCausalReport] = useState(null);
  const [uiExperimentArm, setUiExperimentArm] = useState("adaptive");
  const [uiPolicy, setUiPolicy] = useState({
    id: "deliverable_wide",
    layout: "deliverable_wide",
    autoExpandWhy: false,
    preferredRightTab: "deliverable",
    showQuickSteerChips: false,
    reason: "Adaptive UI ready",
  });
  const [userPickedTab, setUserPickedTab] = useState(false);
  const [baselineInput, setBaselineInput] = useState("");
  const [rightTab, setRightTab] = useState("deliverable");
  const [busy, setBusy] = useState(false);
  const [apiError, setApiError] = useState(null);
  const [behaviourModel, setBehaviourModel] = useState(null);
  const [showBehaviour, setShowBehaviour] = useState(false);
  const [showRatings, setShowRatings] = useState(false);
  const abortRef = useRef(null);

  const activeProjectId = routeProjectId || project?.id || null;
  const activeMode = project?.mode || mode;
  const isBaselineMode = activeMode === "baseline" || activeMode === "test_baseline";
  const isTestMode = activeMode === "test_akyrux" || activeMode === "test_baseline";

  useEffect(() => {
    apiFetch("/api/agents/behaviour-model").then(setBehaviourModel).catch(() => {});
    apiFetch("/api/study/tasks").then((d) => setStudyTasks(d.tasks || {})).catch(() => {});
  }, []);

  useEffect(() => {
    if (!routeProjectId) return;
    let cancelled = false;

    async function loadAndStream() {
      try {
        const token = await getIdToken();
        const [data, evalSummary, policyRes, causalRes] = await Promise.all([
          apiFetch(`/api/projects/${routeProjectId}`, { token }),
          apiFetch(`/api/projects/${routeProjectId}/evaluation-summary`, { token }),
          apiFetch(`/api/projects/${routeProjectId}/ui-policy?experimentArm=${uiExperimentArm}`, { token }).catch(() => null),
          apiFetch("/api/ui-evaluation/causal-report", { token }).catch(() => null),
        ]);
        if (cancelled) return;
        setProject(data.project);
        setGoalInput(data.project.goal || "");
        setMode(data.project.mode || "akyrux");
        setMessages(data.messages || []);
        setActions(data.actions || []);
        setFiles(data.files || []);
        setMetrics(data.metrics || []);
        setBaselineComparison(evalSummary.baselineComparison || null);
        setTimingSummary(evalSummary.timingSummary || null);
        if (policyRes?.policy) {
          setUiPolicy(policyRes.policy);
          if (!userPickedTab && policyRes.policy.preferredRightTab) {
            setRightTab(policyRes.policy.preferredRightTab);
          }
        }
        if (causalRes) setUiCausalReport(causalRes);
      } catch (err) {
        if (!cancelled) setApiError(err.message);
      }

      abortRef.current?.abort();
      const ctrl = new AbortController();
      abortRef.current = ctrl;

      subscribeProjectStream({
        projectId: routeProjectId,
        getToken: () => getIdToken(),
        signal: ctrl.signal,
        onEvent: (type, payload) => {
          if (type === "snapshot") {
            setProject(payload.project);
            setRuntime(payload.runtime);
            setMessages(payload.messages || []);
            setActions(payload.actions || []);
            setFiles(payload.files || []);
            setMetrics(payload.metrics || []);
          } else if (type === "state") {
            setRuntime((prev) => ({ ...prev, ...payload }));
            setProject((prev) =>
              prev
                ? {
                    ...prev,
                    status: payload.projectStatus ?? prev.status,
                    roundCount: payload.roundCount ?? prev.roundCount,
                  }
                : prev
            );
          } else if (type === "proposal" && payload.action) {
            setActions((prev) => [
              ...prev.filter((a) => a.id !== payload.action.id),
              payload.action,
            ]);
          } else if (
            ["executed", "rejected", "steering", "file_updated"].includes(type)
          ) {
            refreshProject(routeProjectId);
          } else if (type === "error") {
            setApiError(payload);
          } else if (type === "escalation") {
            setRuntime((prev) => ({ ...prev, disagreement: payload }));
          }
        },
        onError: (err) => {
          if (!cancelled) setApiError(err.message);
        },
      });
    }

    loadAndStream();
    return () => {
      cancelled = true;
      abortRef.current?.abort();
    };
  }, [routeProjectId]);

  async function refreshProject(pid) {
    try {
      const token = await getIdToken();
      const data = await apiFetch(`/api/projects/${pid}`, { token });
      setProject(data.project);
      setMessages(data.messages || []);
      setActions(data.actions || []);
      setFiles(data.files || []);
      setMetrics(data.metrics || []);
    } catch {
      // ignore transient refresh failure
    }
  }

  async function handleStart(e) {
    e.preventDefault();
    if (!goalInput.trim()) return;
    if (isTestMode && (!participantCode.trim() || !consent)) {
      setApiError("In Test Mode, please enter a participant code and check consent.");
      return;
    }

    setBusy(true);
    setApiError(null);
    try {
      const token = await getIdToken();
      let pid = activeProjectId;
      if (!pid) {
        const testConfig = isTestMode
          ? { taskId, participantCode: participantCode.trim(), consent }
          : null;
        const created = await apiFetch("/api/projects", {
          method: "POST",
          token,
          body: {
            goal: goalInput.trim(),
            title: goalInput.trim().slice(0, 60),
            mode,
            testConfig,
          },
        });
        pid = created.project.id;
        setProject(created.project);
        navigate(`/console/${pid}`, { replace: true });
      }

      let turnRes;
      if (mode === "baseline" || mode === "test_baseline") {
        turnRes = await apiFetch(`/api/projects/${pid}/baseline/chat`, {
          method: "POST",
          token,
          body: { prompt: goalInput.trim() },
        });
      } else {
        turnRes = await apiFetch(`/api/projects/${pid}/start`, {
          method: "POST",
          token,
          body: { userSources: project?.userSources || [] },
        });
      }
      if (turnRes?.error) {
        setApiError(turnRes.error);
      }
      await refreshProject(pid);
    } catch (err) {
      setApiError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function handleBaselineFollowUp(e) {
    e.preventDefault();
    if (!baselineInput.trim() || !activeProjectId) return;
    const text = baselineInput.trim();
    setBaselineInput("");
    await callProjectAction("/baseline/chat", { prompt: text });
  }

  async function callProjectAction(endpoint, body) {
    if (!activeProjectId) return;
    setBusy(true);
    setApiError(null);
    try {
      const token = await getIdToken();
      const res = await apiFetch(`/api/projects/${activeProjectId}${endpoint}`, {
        method: "POST",
        token,
        body,
      });
      if (res?.error) {
        setApiError(res.error);
      }
      await refreshProject(activeProjectId);
      return res;
    } catch (err) {
      setApiError(err.message);
      throw err;
    } finally {
      setBusy(false);
    }
  }

  async function sendUiSignal(signalType, extra = {}, experimentArmOverride = null) {
    if (!activeProjectId) return;
    try {
      const token = await getIdToken();
      await apiFetch(`/api/projects/${activeProjectId}/ui-signals`, {
        method: "POST",
        token,
        body: {
          signalType,
          armId: uiPolicy.id || "balanced",
          context: uiPolicy.context || "planning",
          experimentArm: uiExperimentArm,
          ...extra,
        },
      });
      const polRes = await apiFetch(
        `/api/projects/${activeProjectId}/ui-policy?experimentArm=${experimentArmOverride || uiExperimentArm}`,
        { token }
      ).catch(() => null);
      if (polRes?.policy) setUiPolicy(polRes.policy);
      const causalRes = await apiFetch("/api/ui-evaluation/causal-report", { token }).catch(() => null);
      if (causalRes) setUiCausalReport(causalRes);
    } catch {
      // Non-blocking telemetry
    }
  }

  async function handleExperimentArmChange(nextArm) {
    setUiExperimentArm(nextArm);
    if (nextArm === "static") {
      setUiPolicy({
        id: "balanced",
        layout: "balanced",
        autoExpandWhy: false,
        preferredRightTab: "deliverable",
        showQuickSteerChips: false,
        reason: "Static baseline interface (no adaptation).",
      });
    }
    if (!activeProjectId) return;
    try {
      const token = await getIdToken();
      const polRes = await apiFetch(
        `/api/projects/${activeProjectId}/ui-policy?experimentArm=${nextArm}`,
        { token }
      );
      if (polRes?.policy) setUiPolicy(polRes.policy);
      const causalRes = await apiFetch("/api/ui-evaluation/causal-report", { token }).catch(() => null);
      if (causalRes) setUiCausalReport(causalRes);
    } catch {
      // ignore
    }
  }

  async function handleResetUiPolicy() {
    if (!activeProjectId) return;
    const token = await getIdToken();
    await apiFetch(`/api/projects/${activeProjectId}/ui-policy/reset`, {
      method: "POST",
      token,
      body: {},
    });
    setUiPolicy({
      id: "balanced",
      layout: "balanced",
      autoExpandWhy: false,
      preferredRightTab: "deliverable",
      showQuickSteerChips: false,
      reason: "Reset to static default layout.",
    });
  }

  async function handleWhy(actionId) {
    const token = await getIdToken();
    return apiFetch(`/api/projects/${activeProjectId}/actions/${actionId}/why`, {
      token,
    });
  }

  async function handleDownloadZip() {
    const token = await getIdToken();
    const base = import.meta.env.VITE_API_BASE_URL || "";
    const res = await fetch(`${base}/api/projects/${activeProjectId}/export`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (!res.ok) {
      setApiError("Export failed.");
      return;
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `akyrux-${activeProjectId.slice(0, 8)}.zip`;
    link.click();
    URL.revokeObjectURL(url);
  }

  const activeTaskSheet = studyTasks[project?.testConfig?.taskId || taskId];

  return (
    <main className="console-page">
      {isTestMode && (
        <div className="escalation-banner" role="status">
          <strong>TEST MODE:</strong> Outputs in both modes may intentionally contain
          planted errors. Verify dates, sources, and requirements against the task fact
          sheet.
          {activeTaskSheet && (
            <div style={{ marginTop: 6, fontSize: "0.82rem" }}>
              <strong>{activeTaskSheet.title}:</strong> Date{" "}
              <code>{activeTaskSheet.factSheet.correctDate}</code> &middot; Venue:{" "}
              {activeTaskSheet.factSheet.venue} &middot; Verified source:{" "}
              <code>{activeTaskSheet.factSheet.verifiedSource}</code> &middot;
              Requirement: {activeTaskSheet.factSheet.mandatoryRequirement}
            </div>
          )}
        </div>
      )}

      <form className="panel goal-bar" onSubmit={handleStart}>
        <label htmlFor="goal-input" className="sr-only">
          Project Goal
        </label>
        <input
          id="goal-input"
          type="text"
          className="form-input"
          value={goalInput}
          onChange={(e) => setGoalInput(e.target.value)}
          placeholder={t("console.goalPlaceholder")}
        />
        <select
          aria-label="Collaboration mode"
          className="form-input mode-select"
          value={mode}
          onChange={(e) => setMode(e.target.value)}
          disabled={Boolean(activeProjectId)}
        >
          <option value="akyrux">{t("console.modeAkyrux")}</option>
          <option value="baseline">{t("console.modeBaseline")}</option>
          <option value="test_akyrux">{t("console.modeTestAkyrux")}</option>
          <option value="test_baseline">{t("console.modeTestBaseline")}</option>
        </select>
        <button type="submit" className="btn btn-primary" disabled={busy || !goalInput.trim()}>
          {busy ? t("console.working") : t("console.start")}
        </button>
      </form>

      {!activeProjectId && (mode === "test_akyrux" || mode === "test_baseline") && (
        <div className="panel" style={{ padding: 14, display: "flex", gap: 12, flexWrap: "wrap", alignItems: "center" }}>
          <select
            aria-label="Study Task"
            className="form-input"
            style={{ width: 260 }}
            value={taskId}
            onChange={(e) => {
              setTaskId(e.target.value);
              const t = studyTasks[e.target.value];
              if (t && !goalInput) {
                setGoalInput(`Plan and build a one-page site for ${t.factSheet.eventName}`);
              }
            }}
          >
            <option value="task_a">Task A: College Tech Fest Site</option>
            <option value="task_b">Task B: Blood Donation Camp Site</option>
          </select>
          <input
            type="text"
            className="form-input"
            style={{ width: 170 }}
            placeholder="Participant Code (e.g. P01)"
            value={participantCode}
            onChange={(e) => setParticipantCode(e.target.value)}
          />
          <label style={{ display: "flex", alignItems: "center", gap: 6, fontSize: "0.85rem" }}>
            <input
              type="checkbox"
              checked={consent}
              onChange={(e) => setConsent(e.target.checked)}
            />
            Participant consent confirmed
          </label>
        </div>
      )}

      <ErrorBanner
        error={apiError || runtime.lastError}
        onRetry={() =>
          isBaselineMode
            ? callProjectAction("/baseline/chat", { prompt: goalInput.trim() })
            : callProjectAction("/retry", {})
        }
        onDismiss={() => setApiError(null)}
      />

      <div className="panel ui-adapt-bar" aria-label="Self-Learning UI Controls">
        <div>
          <strong>{t("console.selfLearningUi")}</strong>{" "}
          <span>{uiPolicy.reason}</span>
        </div>
        <div className="card-actions" style={{ marginTop: 0 }}>
          {activeProjectId && (
            <>
              <button
                type="button"
                className="btn btn-ghost"
                style={{ padding: "5px 9px", fontSize: "0.78rem" }}
                onClick={() => sendUiSignal("ux_thumbs_up")}
                title="Reward current UI layout"
              >
                {t("console.helpful")}
              </button>
              <button
                type="button"
                className="btn btn-ghost"
                style={{ padding: "5px 9px", fontSize: "0.78rem" }}
                onClick={() => sendUiSignal("ux_thumbs_down")}
                title="Report UI friction"
              >
                {t("console.friction")}
              </button>
            </>
          )}
          <select
            aria-label="UI Experiment Arm"
            className="form-input"
            style={{ width: 170, padding: "5px 8px", fontSize: "0.78rem" }}
            value={uiExperimentArm}
            onChange={(e) => handleExperimentArmChange(e.target.value)}
          >
            <option value="adaptive">{t("console.uiAdaptive")}</option>
            <option value="static">{t("console.uiStatic")}</option>
            <option value="random_placebo">{t("console.uiPlacebo")}</option>
          </select>
          {activeProjectId && (
            <button
              type="button"
              className="btn btn-ghost"
              style={{ padding: "5px 10px", fontSize: "0.78rem" }}
              onClick={handleResetUiPolicy}
            >
              {t("console.resetUi")}
            </button>
          )}
        </div>
      </div>

      <div className={`console-grid layout-${uiPolicy.layout || "deliverable_wide"}`}>
        <AgentGraph
          agentStates={
            isBaselineMode
              ? { research: "stopped", developer: "stopped" }
              : runtime.agentStates
          }
          roundCount={project?.roundCount || 0}
          maxRounds={6}
          paused={runtime.paused}
          stopped={runtime.stopped || isBaselineMode}
          onPause={() => callProjectAction("/pause", {})}
          onStep={() => callProjectAction("/step", {})}
          onStop={() => callProjectAction("/stop", {})}
          onOpenBehaviourModel={() => setShowBehaviour(true)}
          disabled={!activeProjectId || busy || isBaselineMode}
        />

        {isBaselineMode ? (
          <section className="panel console-col console-middle" aria-label="Baseline Chat">
            <div className="panel-header">
              <span className="panel-eyebrow">BASELINE SINGLE-GEMINI CHAT</span>
              <span className="round-pill">No approval cards</span>
            </div>
            <div className="stream-scroll">
              {messages.map((m) => (
                <div key={m.id} className={`msg-bubble msg-${m.from === "user" ? "user" : "developer"}`}>
                  <div className="msg-head">
                    <strong>{m.from === "user" ? "You" : "Gemini Baseline"}</strong>
                  </div>
                  <pre className="msg-body">
                    {typeof m.content === "string"
                      ? m.content
                      : JSON.stringify(m.content, null, 2)}
                  </pre>
                </div>
              ))}
            </div>
            <form className="steer-bar" onSubmit={handleBaselineFollowUp}>
              <input
                type="text"
                className="form-input"
                value={baselineInput}
                onChange={(e) => setBaselineInput(e.target.value)}
                placeholder="Send follow-up prompt to Baseline Gemini..."
                disabled={!activeProjectId || busy}
              />
              <button type="submit" className="btn btn-purple" disabled={!activeProjectId || busy || !baselineInput.trim()}>
                Send
              </button>
            </form>
          </section>
        ) : (
          <MessageStream
            messages={messages}
            actions={actions}
            escalation={runtime.disagreement}
            onApprove={(id, hash) =>
              callProjectAction(`/actions/${id}/approve`, { contentHash: hash })
            }
            onEdit={(id, editedContent, editNote) =>
              callProjectAction(`/actions/${id}/edit`, { editedContent, editNote })
            }
            onReject={(id, reason) =>
              callProjectAction(`/actions/${id}/reject`, { reason })
            }
            onWhy={handleWhy}
            onSteer={(text) => callProjectAction("/steer", { text })}
            onUiSignal={sendUiSignal}
            autoExpandWhy={Boolean(uiPolicy.autoExpandWhy)}
            showQuickSteerChips={Boolean(uiPolicy.showQuickSteerChips)}
            busy={busy}
          />
        )}

        <aside className="panel console-col console-right" aria-label="Output and Evaluation">
          <div className="tab-header" role="tablist" aria-label="Output tabs">
            <button
              type="button"
              role="tab"
              aria-selected={rightTab === "deliverable"}
              className={`tab-btn ${rightTab === "deliverable" ? "active" : ""}`}
              onClick={() => {
                setUserPickedTab(true);
                setRightTab("deliverable");
                sendUiSignal("tab_switched");
              }}
            >
              {t("console.tabDeliverable")}
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={rightTab === "knowledge"}
              className={`tab-btn ${rightTab === "knowledge" ? "active" : ""}`}
              onClick={() => {
                setUserPickedTab(true);
                setRightTab("knowledge");
                sendUiSignal("tab_switched");
              }}
            >
              {t("console.tabKnowledge")}
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={rightTab === "evaluation"}
              className={`tab-btn ${rightTab === "evaluation" ? "active" : ""}`}
              onClick={() => {
                setUserPickedTab(true);
                setRightTab("evaluation");
                sendUiSignal("tab_switched");
              }}
            >
              {t("console.tabEvaluation")}
            </button>
          </div>

          {rightTab === "deliverable" && (
            <DeliverableTab
              files={files}
              onUndo={(fileId, version) => {
                sendUiSignal("file_undo");
                return callProjectAction(`/files/${fileId}/undo`, {
                  version,
                  confirmed: true,
                });
              }}
              onDownloadZip={handleDownloadZip}
              onUiSignal={sendUiSignal}
              busy={busy}
            />
          )}

          {rightTab === "knowledge" && (
            <KnowledgeTab
              actions={actions}
              userSources={project?.userSources || []}
              onSaveUserSources={(sources) =>
                callProjectAction("/sources", { sources })
              }
            />
          )}

          {rightTab === "evaluation" && (
            <EvaluationTab
              metrics={metrics}
              actions={actions}
              mode={activeMode}
              baselineComparison={baselineComparison}
              timingSummary={timingSummary}
              uiCausalReport={uiCausalReport}
              onOpenRatingForm={activeProjectId ? () => setShowRatings(true) : null}
            />
          )}
        </aside>
      </div>

      <BehaviourModelModal
        model={behaviourModel}
        open={showBehaviour}
        onClose={() => setShowBehaviour(false)}
      />

      <RatingFormsModal
        open={showRatings}
        onClose={() => setShowRatings(false)}
        defaultParticipantCode={project?.testConfig?.participantCode || participantCode}
        isTestMode={isTestMode}
        onSubmit={(payload) => callProjectAction("/ratings", payload)}
      />
    </main>
  );
}
