"""Embeddable PS4 Self-Learning UI runtime injected into every generated HTML deliverable."""

from __future__ import annotations

PS4_RUNTIME_SNIPPET = """
<!-- Akyrux.BoT PS4 Self-Learning UI Management Runtime -->
<style id="akyrux-ps4-style">
  .ps4-badge {
    position: fixed; bottom: 14px; right: 14px; z-index: 9999;
    background: rgba(10, 16, 32, 0.94); color: #f8fafc;
    border: 1px solid rgba(34, 211, 238, 0.45); border-radius: 12px;
    padding: 8px 12px; font-family: system-ui, sans-serif; font-size: 12px;
    box-shadow: 0 8px 24px rgba(0,0,0,0.45); display: flex; align-items: center; gap: 8px;
  }
  .ps4-badge button {
    background: rgba(34, 211, 238, 0.16); color: #38bdf8; border: 1px solid rgba(34, 211, 238, 0.4);
    border-radius: 6px; padding: 3px 8px; cursor: pointer; font-size: 11px; font-weight: 600;
  }
  .ps4-badge button:hover { background: rgba(34, 211, 238, 0.3); }
  .ps4-promoted { outline: 1px solid rgba(34, 211, 238, 0.55); box-shadow: 0 0 14px rgba(34, 211, 238, 0.18); }
</style>
<script id="akyrux-ps4-runtime">
(function () {
  if (window.__akyruxPs4Loaded) return;
  window.__akyruxPs4Loaded = true;

  var STORAGE_KEY = "akyrux_ps4_ui_state_" + (document.title || "site").slice(0, 32);
  var state = { mode: "adaptive", scores: {}, clicks: 0, backtracks: 0, lastClickId: null, lastClickTs: 0 };
  try {
    var saved = localStorage.getItem(STORAGE_KEY);
    if (saved) state = Object.assign(state, JSON.parse(saved));
  } catch (e) {}

  function saveState() {
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(state)); } catch (e) {}
  }

  function assignIds() {
    var candidates = document.querySelectorAll("main section, main article, .card, .widget, .dashboard-card, nav a, nav button, [data-ps4-item]");
    candidates.forEach(function (el, idx) {
      if (!el.dataset.ps4Id) {
        var label = (el.getAttribute("aria-label") || el.textContent || "").trim().slice(0, 28).replace(/\\s+/g, "_");
        el.dataset.ps4Id = "item_" + idx + "_" + (label || "block");
      }
      var parent = el.parentElement;
      if (parent && !parent.dataset.ps4OriginalOrder) {
        Array.from(parent.children).forEach(function (ch, i) {
          if (!ch.dataset.ps4OrigIdx) ch.dataset.ps4OrigIdx = String(i);
        });
        parent.dataset.ps4OriginalOrder = "1";
      }
    });
  }

  function applyOrdering() {
    assignIds();
    var groups = new Set();
    document.querySelectorAll("[data-ps4-id]").forEach(function (el) {
      if (el.parentElement) groups.add(el.parentElement);
    });

    groups.forEach(function (parent) {
      var children = Array.from(parent.children);
      if (children.length < 2) return;
      children.sort(function (a, b) {
        if (state.mode === "static") {
          return Number(a.dataset.ps4OrigIdx || 0) - Number(b.dataset.ps4OrigIdx || 0);
        }
        var sa = state.scores[a.dataset.ps4Id] || 0;
        var sb = state.scores[b.dataset.ps4Id] || 0;
        if (sb !== sa) return sb - sa;
        return Number(a.dataset.ps4OrigIdx || 0) - Number(b.dataset.ps4OrigIdx || 0);
      });
      children.forEach(function (ch) {
        parent.appendChild(ch);
        if (state.mode === "adaptive" && (state.scores[ch.dataset.ps4Id] || 0) > 0) {
          ch.classList.add("ps4-promoted");
        } else {
          ch.classList.remove("ps4-promoted");
        }
      });
    });
    updateBadge();
  }

  function frictionScore() {
    if (state.clicks === 0) return "0.00";
    var raw = (state.backtracks * 1.5) / Math.max(state.clicks, 1);
    return raw.toFixed(2);
  }

  var badgeEl = null;
  function updateBadge() {
    if (!badgeEl) return;
    var modeBtn = badgeEl.querySelector("[data-ps4-toggle]");
    var infoEl = badgeEl.querySelector("[data-ps4-info]");
    if (modeBtn) modeBtn.textContent = state.mode === "adaptive" ? "PS4 Adaptive: ON" : "PS4 Static: ON";
    if (infoEl) infoEl.textContent = "Clicks: " + state.clicks + " | Friction: " + frictionScore();
  }

  function mountBadge() {
    if (document.getElementById("akyrux-ps4-badge")) return;
    badgeEl = document.createElement("div");
    badgeEl.id = "akyrux-ps4-badge";
    badgeEl.className = "ps4-badge";
    badgeEl.innerHTML =
      '<span data-ps4-info>Clicks: 0 | Friction: 0.00</span>' +
      '<button type="button" data-ps4-toggle>PS4 Adaptive: ON</button>' +
      '<button type="button" data-ps4-reset>Reset</button>';
    document.body.appendChild(badgeEl);

    badgeEl.querySelector("[data-ps4-toggle]").addEventListener("click", function (e) {
      e.stopPropagation();
      state.mode = state.mode === "adaptive" ? "static" : "adaptive";
      saveState();
      applyOrdering();
    });
    badgeEl.querySelector("[data-ps4-reset]").addEventListener("click", function (e) {
      e.stopPropagation();
      state.scores = {};
      state.clicks = 0;
      state.backtracks = 0;
      saveState();
      applyOrdering();
    });
    updateBadge();
  }

  document.addEventListener("click", function (e) {
    if (e.target && e.target.closest && e.target.closest("#akyrux-ps4-badge")) return;
    var target = e.target && e.target.closest ? e.target.closest("[data-ps4-id]") : null;
    if (!target) return;
    var id = target.dataset.ps4Id;
    var now = Date.now();
    if (state.lastClickId && state.lastClickId !== id && now - state.lastClickTs < 1400) {
      state.backtracks += 1;
    }
    state.lastClickId = id;
    state.lastClickTs = now;
    state.clicks += 1;
    state.scores[id] = (state.scores[id] || 0) + 1;
    saveState();
    if (state.mode === "adaptive") applyOrdering();
    else updateBadge();
  });

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", function () { mountBadge(); applyOrdering(); });
  } else {
    mountBadge();
    applyOrdering();
  }
})();
</script>
"""


def inject_ps4_runtime(html_content: str) -> str:
    """Embed the PS4 Self-Learning UI runtime into any full generated HTML document."""
    if "akyrux-ps4-runtime" in html_content:
        return html_content
    lower = html_content.lower()
    if not any(tag in lower for tag in ("<html", "<body", "<!doctype")):
        return html_content
    idx = lower.rfind("</body>")
    if idx != -1:
        return html_content[:idx] + PS4_RUNTIME_SNIPPET + "\n" + html_content[idx:]
    return html_content + "\n" + PS4_RUNTIME_SNIPPET
