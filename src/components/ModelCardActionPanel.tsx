/**
 * Sticky right-side action panel for the Model Card.
 *
 * Three exclusive states:
 *   - not-downloaded: variant picker + Download button
 *   - downloading:    progress bar + Cancel (self-polled for this model only)
 *   - local:          Load + Delete + per-model storage block
 *
 * Self-contained: variants are fetched by id, and once a download is started
 * from this panel the component polls /api/downloads at 2s intervals just for
 * this model id until the task leaves the active list.
 */

import { useEffect, useState } from "react";
import {
  api,
  DownloadVariant,
  DownloadTask,
  LocalModelInfo,
  RemoteModelInfo,
} from "../lib/api";
import { formatMB } from "../lib/formatting";

const POLL_INTERVAL_MS = 2000;

interface Props {
  remote: RemoteModelInfo | null;
  local: LocalModelInfo | null;
  onLoad: () => void;
  onDelete: () => void;
}

export default function ModelCardActionPanel({
  remote,
  local,
  onLoad,
  onDelete,
}: Props) {
  const [variants, setVariants] = useState<DownloadVariant[]>([]);
  const [variantsLoading, setVariantsLoading] = useState(false);
  const [selVariantKey, setSelVariantKey] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [download, setDownload] = useState<DownloadTask | null>(null);

  const isLocal = !!local;
  const isDownloading =
    !!download && (download.status === "downloading" || download.status === "queued");
  const modelId = remote?.id ?? local?.id ?? "";
  const source = remote?.source ?? "huggingface";

  // One-shot lookup: when the panel opens for a remote model, see if there's
  // already a download in flight for this id. The result feeds the
  // `isDownloading` branch and primes the active-poll effect below.
  useEffect(() => {
    if (!modelId || isLocal) return;
    let cancelled = false;
    api.getDownloads()
      .then((list) => {
        if (cancelled) return;
        const match = list.find((d) => d.model_id === modelId) ?? null;
        if (match) setDownload(match);
      })
      .catch(() => { /* ignore */ });
    return () => { cancelled = true; };
  }, [modelId, isLocal]);

  // Active poll — only runs while a download exists for this model. Stops as
  // soon as the task leaves the active list or status flips to terminal.
  useEffect(() => {
    if (!isDownloading) return;
    let cancelled = false;
    const tick = async () => {
      if (document.hidden) return;
      try {
        const list = await api.getDownloads();
        if (cancelled) return;
        const match = list.find((d) => d.model_id === modelId) ?? null;
        setDownload(match);
      } catch {
        // ignore poll errors
      }
    };
    const timer = window.setInterval(tick, POLL_INTERVAL_MS);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [isDownloading, modelId]);

  useEffect(() => {
    if (isLocal || isDownloading || !remote) return;
    let cancelled = false;
    setVariantsLoading(true);
    api
      .getVariants(remote.id)
      .then((v) => {
        if (cancelled) return;
        setVariants(v);
        const rec = v.find((x) => x.is_recommended) ?? v[0] ?? null;
        setSelVariantKey(rec?.key ?? null);
      })
      .catch((e) => {
        if (!cancelled) setError(e.message ?? "Failed to load variants");
      })
      .finally(() => {
        if (!cancelled) setVariantsLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [remote, isLocal, isDownloading]);

  const handleDownload = async () => {
    if (!remote || !selVariantKey) return;
    try {
      await api.startDownload(
        remote.id,
        source,
        remote.name,
        remote.download_url,
        selVariantKey,
      );
      // Trigger the poll loop immediately by setting a placeholder task.
      // Next tick replaces it with the real one.
      setDownload({
        model_id: remote.id,
        model_name: remote.name,
        source,
        status: "queued",
        progress: 0,
        downloaded_mb: 0,
        total_mb: 0,
        speed_mbps: 0,
        error: "",
        current_file: "",
        files: [],
      });
    } catch (e: any) {
      setError(e.message ?? "Download failed");
    }
  };

  const handleCancel = async () => {
    if (!modelId) return;
    try {
      await api.cancelDownload(modelId);
      setDownload(null);
    } catch (e: any) {
      setError(e.message ?? "Cancel failed");
    }
  };

  if (isLocal) {
    return (
      <aside className="model-card__action-panel">
        <button className="model-card__primary" onClick={onLoad}>
          Load model
        </button>
        <div className="model-card__action-meta">
          <div>Size: {formatMB(local!.size_mb)}</div>
          {local!.format && <div>Format: {local!.format}</div>}
        </div>
        <button className="model-card__danger" onClick={onDelete}>
          Delete from disk
        </button>
        {error && <div className="model-card__error">{error}</div>}
      </aside>
    );
  }

  if (isDownloading) {
    const pct = Math.round((download?.progress ?? 0) * 100);
    return (
      <aside className="model-card__action-panel">
        <div className="model-card__download-status">Downloading… {pct}%</div>
        <progress max={100} value={pct} className="model-card__progress" />
        <div className="model-card__action-meta">
          <div>
            {formatMB(download?.downloaded_mb ?? 0)} of {formatMB(download?.total_mb ?? 0)}
          </div>
          {download?.speed_mbps ? <div>{download.speed_mbps.toFixed(2)} MB/s</div> : null}
        </div>
        <button className="model-card__danger" onClick={handleCancel}>
          Cancel download
        </button>
        {error && <div className="model-card__error">{error}</div>}
      </aside>
    );
  }

  // Not-downloaded
  const selectedVariant = variants.find((v) => v.key === selVariantKey);
  return (
    <aside className="model-card__action-panel">
      {variantsLoading && <div>Loading variants…</div>}
      {!variantsLoading && variants.length > 0 && (
        <div className="model-card__variants">
          <label className="model-card__variants-label">Variant</label>
          <select
            value={selVariantKey ?? ""}
            onChange={(e) => setSelVariantKey(e.target.value || null)}
          >
            {variants.map((v) => (
              <option
                key={v.key}
                value={v.key}
                disabled={v.compatibility === "no_space"}
              >
                {v.label} — {formatMB(v.total_size_mb)}
                {v.compatibility === "no_space" ? " (no space)" : ""}
              </option>
            ))}
          </select>
        </div>
      )}
      <button
        className="model-card__primary"
        disabled={
          !remote ||
          variantsLoading ||
          (variants.length > 0 && selectedVariant?.compatibility === "no_space")
        }
        onClick={handleDownload}
      >
        Download
      </button>
      {error && <div className="model-card__error">{error}</div>}
    </aside>
  );
}
