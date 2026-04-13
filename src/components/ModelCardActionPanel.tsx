/**
 * Sticky right-side action panel for the Model Card.
 *
 * Three exclusive states (driven by props):
 *   - not-downloaded: variant picker + Download button
 *   - downloading:    progress bar + Cancel
 *   - local:          Load + Delete + per-model storage block
 *
 * Logic is lifted from ModelBrowser.tsx — it works as-is, it just lived in
 * a cramped two-column layout. This component is presentational; the parent
 * ModelCard supplies the data and callbacks.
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

interface Props {
  remote: RemoteModelInfo | null;
  local: LocalModelInfo | null;
  download: DownloadTask | null;
  onLoad: () => void;
  onDelete: () => void;
  onDownloadStarted: () => void;
  onDownloadCancelled: () => void;
}

export default function ModelCardActionPanel({
  remote,
  local,
  download,
  onLoad,
  onDelete,
  onDownloadStarted,
  onDownloadCancelled,
}: Props) {
  const [variants, setVariants] = useState<DownloadVariant[]>([]);
  const [variantsLoading, setVariantsLoading] = useState(false);
  const [selVariantKey, setSelVariantKey] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const isLocal = !!local;
  const isDownloading =
    !!download && (download.status === "downloading" || download.status === "queued");
  const modelId = remote?.id ?? local?.id ?? "";
  const source = remote?.source ?? "huggingface";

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
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [remote?.id, isLocal, isDownloading]);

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
      onDownloadStarted();
    } catch (e: any) {
      setError(e.message ?? "Download failed");
    }
  };

  const handleCancel = async () => {
    if (!modelId) return;
    try {
      await api.cancelDownload(modelId);
      onDownloadCancelled();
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
