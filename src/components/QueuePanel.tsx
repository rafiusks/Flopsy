/**
 * QueuePanel — persistent panel showing active and recent jobs.
 *
 * Mounts at the app level. Shows running job progress, queued jobs
 * with position indicators, and auto-hides when the queue is empty.
 */

import { useState, useEffect, useRef } from "react";
import { QueueJob } from "@/hooks/useJobQueue";
import { api, DownloadTask } from "@/lib/api";
import { truncate } from "@/lib/formatting";

interface Props {
  activeJobs: QueueJob[];
  connected: boolean;
  onCancel: (jobId: string) => void;
  onClose?: () => void;
}

export default function QueuePanel({
  activeJobs,
  connected,
  onCancel,
  onClose,
}: Props) {
  const panelRef = useRef<HTMLDivElement>(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;
  const [downloads, setDownloads] = useState<DownloadTask[]>([]);

  useEffect(() => {
    panelRef.current?.focus();
  }, []);

  // Poll /api/downloads for active GGUF downloads
  useEffect(() => {
    let cancelled = false;
    const poll = async () => {
      try {
        const all = await api.getDownloads();
        if (!cancelled) {
          setDownloads(all.filter((d) =>
            d.model_id.length === 36 && // UUID — GGUF downloads use UUID as model_id
            (d.status === "downloading" || d.status === "queued")
          ));
        }
      } catch { /* ignore */ }
    };
    poll();
    const interval = setInterval(poll, 2000);
    return () => { cancelled = true; clearInterval(interval); };
  }, []);

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onCloseRef.current?.();
    };
    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, []);

  return (
    <div
      className="queue-panel"
      role="region"
      aria-label="Job Queue"
      ref={panelRef}
      tabIndex={-1}
    >
      <div className="queue-panel__header">
        <span className="queue-panel__title">
          Queue {activeJobs.length + downloads.length > 0 ? `(${activeJobs.length + downloads.length})` : ""}
        </span>
        <div className="queue-panel__header-right">
          {!connected && (
            <span className="queue-panel__disconnected">Reconnecting...</span>
          )}
          {onClose && (
            <button className="queue-panel__close" onClick={onClose} title="Close" aria-label="Close queue panel">
              {"\u2715"}
            </button>
          )}
        </div>
      </div>

      <div className="queue-panel__list" role="list" aria-live="polite">
        {activeJobs.length === 0 && downloads.length === 0 && (
          <div className="queue-panel__empty">No active jobs</div>
        )}
        {activeJobs.map((job, idx) => (
          <QueueJobCard
            key={job.id}
            job={job}
            position={idx}
            onCancel={() => onCancel(job.id)}
          />
        ))}
        {downloads.map((dl) => (
          <DownloadCard key={dl.model_id} task={dl} />
        ))}
      </div>
    </div>
  );
}


function QueueJobCard({
  job,
  position,
  onCancel,
}: {
  job: QueueJob;
  position: number;
  onCancel: () => void;
}) {
  const isRunning = job.status === "running";
  const progress =
    job.total_steps > 0
      ? Math.round((job.current_step / job.total_steps) * 100)
      : 0;

  return (
    <div className={`queue-card queue-card--${job.status}`} role="listitem">
      <div className="queue-card__header">
        <span className="queue-card__icon">
          {isRunning ? "\u25B6" : "\u23F3"}
        </span>
        <span className="queue-card__type">{formatJobType(job)}</span>
        <button
          className="queue-card__cancel"
          onClick={onCancel}
          title="Cancel job"
          aria-label="Cancel job"
        >
          {"\u2715"}
        </button>
      </div>

      {isRunning && job.type === "generate" && (
        <div className="queue-card__progress">
          <div className="queue-card__progress-bar">
            <div
              className="queue-card__progress-fill"
              style={{ width: `${progress}%` }}
            />
          </div>
          <span className="queue-card__step">
            Step {job.current_step}/{job.total_steps}
          </span>
        </div>
      )}

      {isRunning && job.preview_b64 && (
        <img
          className="queue-card__preview"
          src={`data:image/jpeg;base64,${job.preview_b64}`}
          alt="Preview"
        />
      )}

      {!isRunning && (
        <span className="queue-card__position">
          #{position + 1} in queue
        </span>
      )}
    </div>
  );
}


function DownloadCard({ task }: { task: DownloadTask }) {
  const pct = Math.round(task.progress * 100);
  const name = task.model_name.replace(/\.gguf$/i, "");
  const [action, setAction] = useState<"pausing" | "cancelling" | null>(null);

  const handlePause = async () => {
    setAction("pausing");
    try { await api.chat.pauseDownload(task.model_id); } catch { setAction(null); }
  };
  const handleCancel = async () => {
    setAction("cancelling");
    try { await api.chat.cancelDownload(task.model_id); } catch { setAction(null); }
  };

  const statusLabel = action === "pausing"
    ? "Pausing..."
    : action === "cancelling"
      ? "Cancelling..."
      : task.status === "downloading"
        ? `${pct}% · ${task.speed_mbps.toFixed(1)} MB/s`
        : "Starting...";

  return (
    <div className={`queue-card queue-card--running${action ? " queue-card--fading" : ""}`} role="listitem">
      <div className="queue-card__header">
        <span className="queue-card__icon">{"\u2B07"}</span>
        <span className="queue-card__type">
          {truncate(name, 30)}
        </span>
        {!action && (
          <div className="queue-card__actions">
            <button
              className="queue-card__cancel"
              onClick={handlePause}
              title="Pause download"
              aria-label="Pause download"
            >
              {"\u23F8"}
            </button>
            <button
              className="queue-card__cancel"
              onClick={handleCancel}
              title="Cancel download"
              aria-label="Cancel download"
            >
              {"\u2715"}
            </button>
          </div>
        )}
      </div>
      <div className="queue-card__progress">
        <div className="queue-card__progress-bar">
          <div className="queue-card__progress-fill" style={{ width: `${pct}%` }} />
        </div>
        <span className="queue-card__step">{statusLabel}</span>
      </div>
    </div>
  );
}


function formatJobType(job: QueueJob): string {
  switch (job.type) {
    case "generate": {
      const prompt = (job.params.prompt as string) ?? "";
      return `Generate "${truncate(prompt, 30)}"`;
    }
    case "upscale":
      return `Upscale ${job.params.scale ?? 4}x`;
    case "face_restore":
      return "Fix Faces";
    case "enhance":
      return "Enhance";
    default:
      return job.type;
  }
}
