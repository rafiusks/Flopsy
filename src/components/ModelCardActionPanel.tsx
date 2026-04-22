/**
 * Sticky right-side action panel for the Model Card.
 *
 * Three exclusive states:
 *   - not-downloaded: variant picker + Download button
 *   - downloading:    progress bar + Cancel
 *   - local:          Load + Delete + per-model storage block
 *
 * Download state comes from the shared useDownloads() subscription.
 */

import { useEffect, useState } from "react";
import {
  api,
  DownloadVariant,
  LocalModelInfo,
  RemoteModelInfo,
} from "../lib/api";
import { formatMB, getErrorMessage } from "../lib/formatting";
import { useDownloads } from "../hooks/useDownloads";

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

  const isLocal = !!local;
  const modelId = remote?.id ?? local?.id ?? "";
  const source = remote?.source ?? "huggingface";

  const { tasks, refresh } = useDownloads();
  const download = isLocal ? null : (tasks.find((d) => d.model_id === modelId) ?? null);
  const isDownloading =
    !!download && (download.status === "downloading" || download.status === "queued");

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
        if (!cancelled) setError(getErrorMessage(e, "Failed to load variants"));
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
      refresh();
    } catch (e) {
      setError(getErrorMessage(e, "Download failed"));
    }
  };

  const handleCancel = async () => {
    if (!modelId) return;
    try {
      await api.cancelDownload(modelId);
      refresh();
    } catch (e) {
      setError(getErrorMessage(e, "Cancel failed"));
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
