import React, { useEffect, useMemo, useState } from "react";
import { useLanguage } from "../context/LanguageContext";

export default function DeliverableTab({
  files = [],
  onUndo,
  onDownloadZip,
  onUiSignal,
  busy = false,
}) {
  const { t } = useLanguage();
  const [selectedFileId, setSelectedFileId] = useState(null);
  const [showPreview, setShowPreview] = useState(true);
  const [undoTarget, setUndoTarget] = useState(null);
  const [isFullscreen, setIsFullscreen] = useState(false);

  const activeFile = useMemo(() => {
    if (!files.length) return null;
    return files.find((f) => f.id === selectedFileId) || files[0];
  }, [files, selectedFileId]);

  const htmlEntry = useMemo(() => {
    const htmlFile =
      files.find((f) => f.path.endsWith(".html")) ||
      files.find((f) => (f.content || "").includes("<html"));
    if (!htmlFile) return null;
    const cssFiles = files.filter((f) => f.path.endsWith(".css"));
    const jsFiles = files.filter((f) => f.path.endsWith(".js"));
    let doc = htmlFile.content || "";
    if (cssFiles.length) {
      doc += `\n<style>${cssFiles.map((c) => c.content).join("\n")}</style>`;
    }
    if (jsFiles.length) {
      doc += `\n<script>${jsFiles.map((j) => j.content).join("\n")}<\/script>`;
    }
    return doc;
  }, [files]);

  useEffect(() => {
    function onKeyDown(e) {
      if (e.key === "Escape" && isFullscreen) {
        setIsFullscreen(false);
        return;
      }
      // Keyboard shortcut Ctrl+Shift+F (or Alt+F) toggles fullscreen output when files exist
      if ((e.altKey || (e.ctrlKey && e.shiftKey)) && e.key.toLowerCase() === "f" && files.length) {
        e.preventDefault();
        setIsFullscreen((prev) => !prev);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [isFullscreen, files.length]);

  async function confirmUndo() {
    if (!undoTarget || !activeFile) return;
    await onUndo(activeFile.id, undoTarget);
    setUndoTarget(null);
  }

  return (
    <div className="tab-body">
      <div className="deliverable-toolbar">
        <div className="card-actions" style={{ marginTop: 0 }}>
          <button
            type="button"
            className="btn btn-ghost"
            onClick={() => setShowPreview((p) => !p)}
            disabled={!htmlEntry}
          >
            {showPreview ? t("console.viewCode") : t("console.preview")}
          </button>
          <button
            type="button"
            className="btn btn-purple"
            onClick={() => {
              onUiSignal?.("fullscreen_opened");
              setIsFullscreen(true);
            }}
            disabled={!files.length}
            title="Full Screen Output (Alt+F)"
          >
            {t("console.fullScreen")}
          </button>
        </div>
        <button
          type="button"
          className="btn btn-cyan"
          onClick={onDownloadZip}
          disabled={!files.length || busy}
        >
          {t("console.downloadZip")}
        </button>
      </div>

      {!files.length ? (
        <p className="empty-hint">{t("console.noFiles")}</p>
      ) : (
        <>
          <div className="file-pills" role="list">
            {files.map((f) => (
              <button
                key={f.id}
                type="button"
                className={`file-pill ${activeFile?.id === f.id ? "active" : ""}`}
                onClick={() => setSelectedFileId(f.id)}
              >
                {f.path} (v{f.currentVersion})
              </button>
            ))}
          </div>

          {showPreview && htmlEntry ? (
            <iframe
              title="Sandboxed Deliverable Preview"
              className="preview-frame"
              sandbox="allow-scripts"
              srcDoc={htmlEntry}
            />
          ) : (
            <pre className="code-viewer">{activeFile?.content || ""}</pre>
          )}

          {activeFile && (
            <div className="version-box">
              <strong>{t("console.versionsProvenance")} ({activeFile.path})</strong>
              <ul className="version-list">
                {[...(activeFile.versions || [])].reverse().map((v) => (
                  <li key={v.version} className="version-item">
                    <div>
                      <span>v{v.version}</span> &middot;{" "}
                      <span>{v.agent}</span> &middot;{" "}
                      <span>{v.approvalId?.slice(0, 12)}</span>
                      {v.userEdited && <span> &middot; {t("console.editedByUser")}</span>}
                    </div>
                    {v.version !== activeFile.currentVersion && (
                      <button
                        type="button"
                        className="btn btn-ghost"
                        style={{ padding: "4px 10px", fontSize: "0.78rem" }}
                        onClick={() => setUndoTarget(v.version)}
                        disabled={busy}
                      >
                        {t("console.undoTo")}{v.version}
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {undoTarget !== null && (
            <div className="confirm-undo" role="alertdialog" aria-label="Confirm Undo">
              <p>
                <strong>{activeFile?.path}</strong> &rarr;{" "}
                <strong>v{undoTarget}</strong>
              </p>
              <div className="card-actions">
                <button type="button" className="btn btn-cyan" onClick={confirmUndo}>
                  {t("console.confirmRestore")}
                </button>
                <button
                  type="button"
                  className="btn btn-ghost"
                  onClick={() => setUndoTarget(null)}
                >
                  {t("history.cancel")}
                </button>
              </div>
            </div>
          )}

          {isFullscreen && (
            <div
              className="fullscreen-output-overlay"
              role="dialog"
              aria-modal="true"
              aria-label="Full Screen Deliverable Output"
            >
              <div className="fullscreen-output-bar">
                <div>
                  <strong>{activeFile?.path}</strong>{" "}
                  <span style={{ color: "var(--text-secondary)", fontSize: "0.85rem" }}>
                    (Sandboxed Output &middot; Press Esc or Alt+F to exit)
                  </span>
                </div>
                <div className="card-actions" style={{ marginTop: 0 }}>
                  <button
                    type="button"
                    className="btn btn-ghost"
                    onClick={() => setShowPreview((p) => !p)}
                    disabled={!htmlEntry}
                  >
                    {showPreview ? "View Code" : "Sandboxed Preview"}
                  </button>
                  <button
                    type="button"
                    className="btn btn-cyan"
                    onClick={onDownloadZip}
                    disabled={busy}
                  >
                    Download ZIP
                  </button>
                  <button
                    type="button"
                    className="btn btn-danger"
                    onClick={() => setIsFullscreen(false)}
                  >
                    Exit Full Screen
                  </button>
                </div>
              </div>

              {showPreview && htmlEntry ? (
                <iframe
                  title="Full Screen Sandboxed Preview"
                  className="fullscreen-output-frame"
                  sandbox="allow-scripts"
                  srcDoc={htmlEntry}
                />
              ) : (
                <pre className="fullscreen-code-viewer">{activeFile?.content || ""}</pre>
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
}
