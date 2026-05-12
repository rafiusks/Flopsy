/**
 * Detail view for a single GGUF model repo.
 *
 * Shows README (lazy), file picker table with RAM estimates and
 * compatibility badges, download actions.
 */

import { lazy, Suspense, useCallback } from "react";
import type { ChatDiscoverModel, DownloadTask } from "../lib/apiTypes";
import { formatMB, modelBaseName } from "../lib/formatting";
import { useChatModelDetail } from "../hooks/useChatModelDetail";

const ModelCardReadme = lazy(() => import("./ModelCardReadme"));

interface Props {
  model: ChatDiscoverModel;
  onLoadInChat?: (filename: string) => void;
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

export default function ChatModelDetail({ model, onLoadInChat }: Props) {
  const {
    files,
    filesError,
    filesLoading,
    readme,
    downloading,
    downloadProgress,
    downloadedFile,
    downloadFile,
    retryFiles,
  } = useChatModelDetail(model.id);

  const handleOpenInChat = useCallback(() => {
    if (!downloadedFile) return;
    onLoadInChat?.(downloadedFile.filename);
  }, [downloadedFile, onLoadInChat]);

  const handleOpenFileInChat = useCallback(
    (filename: string) => {
      onLoadInChat?.(filename);
    },
    [onLoadInChat],
  );

  const repoName = modelBaseName(model.id);

  return (
    <div className="chat-models__detail">
      <div className="chat-models__detail-header">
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
              <button className="chat-models__retry-btn" onClick={() => void retryFiles()}>Retry</button>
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
                              onClick={() => handleOpenFileInChat(f.filename)}
                            >
                              Open in Chat →
                            </button>
                          ) : isDownloading ? (
                            <DownloadProgress task={downloadProgress.get(f.filename)} />
                          ) : (
                            <button
                              className="chat-models__download-btn"
                              onClick={() => void downloadFile(f.filename)}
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
              <ModelCardReadme markdown={readme} modelId={model.id} source="huggingface" />
            </Suspense>
          </section>
        )}
      </div>
    </div>
  );
}
