/**
 * Detail view for a single GGUF model repo.
 *
 * Shows README (lazy), file picker table with RAM estimates and
 * compatibility badges, download actions.
 */

import { lazy, Suspense, useEffect, useRef, useState, useCallback } from "react";
import { api, ChatDiscoverModel, GGUFFile, DownloadTask } from "../lib/api";
import { formatMB, modelBaseName } from "../lib/formatting";
import { AppSection } from "./IconRail";

const ModelCardReadme = lazy(() => import("./ModelCardReadme"));

interface Props {
  model: ChatDiscoverModel;
  onBack: () => void;
  onNavigate?: (section: AppSection, params?: Record<string, unknown>) => void;
}

const STATUS_COLORS: Record<string, string> = {
  recommended: "var(--green)",
  fits: "var(--accent)",
  tight: "var(--yellow)",
  too_large: "var(--red)",
  downloaded: "#a855f7", // purple
};

const STATUS_LABELS: Record<string, string> = {
  recommended: "Recommended",
  fits: "Fits",
  tight: "Tight",
  too_large: "Too large",
  downloaded: "Downloaded",
};

function DownloadProgress({ task }: { task?: DownloadTask }) {
  const pct = task ? Math.round(task.progress * 100) : 0;
  const label = task?.status === "downloading"
    ? `${pct}% (${task.speed_mbps.toFixed(1)} MB/s)`
    : "Starting...";
  return (
    <button className="chat-models__download-btn chat-models__download-btn--active" disabled>
      {label}
    </button>
  );
}

export default function ChatModelDetail({ model, onBack, onNavigate }: Props) {
  const [files, setFiles] = useState<GGUFFile[] | null>(null);
  const [filesError, setFilesError] = useState<string | null>(null);
  const [filesLoading, setFilesLoading] = useState(true);
  const [readme, setReadme] = useState<string | null>(null);
  const [downloading, setDownloading] = useState<Set<string>>(new Set());
  const [dlProgress, setDlProgress] = useState<Map<string, DownloadTask>>(new Map());
  const mountedRef = useRef(true);
  useEffect(() => { mountedRef.current = true; return () => { mountedRef.current = false; }; }, []);

  // Poll download progress while any file is queued/downloading
  useEffect(() => {
    if (downloading.size === 0) return;
    let cancelled = false;
    const poll = async () => {
      try {
        const tasks = await api.getDownloads();
        if (cancelled) return;
        const map = new Map<string, DownloadTask>();
        for (const t of tasks) {
          if (downloading.has(t.model_name)) map.set(t.model_name, t);
        }
        setDlProgress(map);
        // If all completed, refresh file list and clear downloading set
        const allDone = [...downloading].every((fn) => {
          const task = map.get(fn);
          return task && (task.status === "completed" || task.status === "failed" || task.status === "cancelled");
        });
        if (allDone) {
          setDownloading(new Set());
          const updated = await api.chat.getGGUFFiles(model.id);
          if (!cancelled) setFiles(updated.files);
        }
      } catch { /* ignore poll errors */ }
    };
    poll();
    const interval = setInterval(poll, 2000);
    return () => { cancelled = true; clearInterval(interval); };
  }, [downloading, model.id]);

  // Fetch files + README in parallel
  useEffect(() => {
    let cancelled = false;
    setFilesLoading(true);
    setFilesError(null);
    setFiles(null);
    setReadme(null);
    setDownloading(new Set());

    api.chat.getGGUFFiles(model.id)
      .then((r) => { if (!cancelled) { setFiles(r.files); setFilesLoading(false); } })
      .catch(() => { if (!cancelled) { setFilesError("Failed to list files"); setFilesLoading(false); } });

    api.getModelReadme(model.id, "huggingface")
      .then((r) => { if (!cancelled && r.readme) setReadme(r.readme); })
      .catch(() => { /* README is optional */ });

    return () => { cancelled = true; };
  }, [model.id]);

  // Escape key
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (e.key === "Escape") onBack();
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [onBack]);

  const handleDownload = useCallback(async (filename: string) => {
    setDownloading((prev) => new Set(prev).add(filename));
    try {
      await api.chat.download(model.id, filename);
      // POST succeeded — keep in downloading set so button stays "Queued".
      // The download runs in the background; QueuePanel shows progress.
    } catch {
      // Download submission failed — remove from downloading set
      if (!mountedRef.current) return;
      setDownloading((prev) => {
        const next = new Set(prev);
        next.delete(filename);
        return next;
      });
    }
  }, [model.id]);

  const handleRetryFiles = useCallback(() => {
    setFilesLoading(true);
    setFilesError(null);
    api.chat.getGGUFFiles(model.id)
      .then((r) => { if (mountedRef.current) { setFiles(r.files); setFilesLoading(false); } })
      .catch(() => { if (mountedRef.current) { setFilesError("Failed to list files"); setFilesLoading(false); } });
  }, [model.id]);

  const downloadedFile = files?.find((f) => f.status === "downloaded");

  const handleOpenInChat = useCallback(() => {
    if (!downloadedFile) return;
    onNavigate?.("chat", { loadModel: downloadedFile.filename });
  }, [downloadedFile, onNavigate]);

  const repoName = modelBaseName(model.id);

  return (
    <div className="chat-models__detail">
      <div className="chat-models__detail-header">
        <button className="chat-models__back-btn" onClick={onBack}>
          ← Back to search
        </button>
        <div>
          <h2 className="chat-models__detail-title">{repoName}</h2>
          {model.author && (
            <div className="chat-models__detail-author">by {model.author}</div>
          )}
        </div>
        {downloadedFile && (
          <button className="chat-models__open-chat-btn" onClick={handleOpenInChat}>
            Open in Chat →
          </button>
        )}
      </div>

      <div className="chat-models__detail-body">
        {/* GGUF file picker table — above README like LM Studio */}
        <section className="chat-models__detail-files">
          <h3 className="chat-models__detail-section-title">GGUF Files</h3>

          {filesLoading && (
            <div className="chat-models__detail-spinner">
              <div className="chat-models__spinner" />
              <span>Loading files...</span>
            </div>
          )}

          {filesError && (
            <div className="chat-models__empty">
              <p>{filesError}</p>
              <button className="chat-models__retry-btn" onClick={handleRetryFiles}>Retry</button>
            </div>
          )}

          {files && files.length === 0 && (
            <div className="chat-models__empty">
              <p>No GGUF files found in this repository</p>
            </div>
          )}

          {files && files.length > 0 && (
            <div className="chat-models__file-table-wrap">
              <table className="chat-models__file-table">
                <thead>
                  <tr>
                    <th>Filename</th>
                    <th>Size</th>
                    <th>RAM Estimate</th>
                    <th>Status</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {files.map((f) => {
                    const sizeMB = Math.round(f.size_bytes / (1024 * 1024));
                    const ramMB = f.ram_estimate_mb;
                    const statusColor = STATUS_COLORS[f.status] ?? "var(--text-muted)";
                    const statusLabel = STATUS_LABELS[f.status] ?? f.status;
                    const isDownloading = downloading.has(f.filename);
                    const isDownloaded = f.status === "downloaded";

                    return (
                      <tr key={f.filename}>
                        <td className="chat-models__file-name" title={f.filename}>
                          {f.filename}
                        </td>
                        <td>{formatMB(sizeMB)}</td>
                        <td>{formatMB(ramMB)}</td>
                        <td>
                          <span
                            className="chat-models__status-badge"
                            style={{ color: statusColor, borderColor: statusColor }}
                          >
                            {statusLabel}
                          </span>
                        </td>
                        <td>
                          {isDownloaded ? (
                            <button
                              className="chat-models__open-chat-btn chat-models__open-chat-btn--small"
                              onClick={handleOpenInChat}
                            >
                              Open in Chat →
                            </button>
                          ) : isDownloading ? (
                            <DownloadProgress task={dlProgress.get(f.filename)} />
                          ) : (
                            <button
                              className="chat-models__download-btn"
                              onClick={() => handleDownload(f.filename)}
                            >
                              Download
                            </button>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {/* README section */}
        {readme && (
          <section className="chat-models__detail-readme">
            <h3 className="chat-models__detail-section-title">README</h3>
            <Suspense fallback={<div className="chat-models__readme-loading">Loading...</div>}>
              <ModelCardReadme markdown={readme} />
            </Suspense>
          </section>
        )}
      </div>
    </div>
  );
}
