/**
 * Sticky right-side action panel for the Model Card.
 *
 * Three exclusive states:
 *   - not-downloaded: variant picker + Download button
 *   - downloading:    progress bar + Cancel
 *   - local:          Load + Delete + per-model storage block
 *
 * Download state and actions come from the shared model catalog provider.
 */

import { useEffect, useState } from "react";
import type {
  DownloadVariant,
  LocalModelInfo,
  RemoteModelInfo,
} from "../lib/apiTypes";
import { formatMB, getErrorMessage } from "../lib/formatting";
import { useModelCatalog } from "../hooks/useModelCatalog";

interface Props {
  remote: RemoteModelInfo | null;
  local: LocalModelInfo | null;
  onLoad: () => void;
  onDelete: () => void;
}

function variantTitle(variant: DownloadVariant, remote?: RemoteModelInfo | null): string {
  if (isDiffusersVariant(variant)) {
    return remote?.arch === "z-image"
      ? "Full Z-Image Diffusers pipeline"
      : "Full Diffusers pipeline";
  }
  return variant.label;
}

function isDiffusersVariant(variant: DownloadVariant): boolean {
  return variant.format === "diffusers" || variant.key === "diffusers";
}

function variantNotes(variant: DownloadVariant): string[] {
  if (isDiffusersVariant(variant)) {
    return [
      "Includes transformer, text encoder, tokenizer, scheduler, and VAE.",
      "Not the GGUF Q4/Q8 files shown on Hugging Face.",
    ];
  }
  return [variant.is_recommended ? "Recommended package for this model" : "Alternative package"];
}

function variantFacts(variant: DownloadVariant): string {
  const files = variant.file_count === 1 ? "file" : "files";
  const packagePath = isDiffusersVariant(variant) ? " · /diffusers" : "";
  return `${formatMB(variant.total_size_mb)} · ${variant.file_count} ${files}${packagePath}`;
}

function downloadButtonLabel(variant: DownloadVariant | undefined): string {
  if (!variant) return "Download";
  if (variant.compatibility === "no_space") return "Not enough disk space";
  return `Download ${formatMB(variant.total_size_mb)}`;
}

function VariantSummary({
  remote,
  variant,
}: {
  remote?: RemoteModelInfo | null;
  variant: DownloadVariant;
}) {
  return (
    <div className="model-card__variant-summary" aria-label="Selected download package">
      <div className="model-card__variant-name">{variantTitle(variant, remote)}</div>
      <div className="model-card__variant-facts">{variantFacts(variant)}</div>
      {variantNotes(variant).map((note) => (
        <div key={note} className="model-card__variant-note">{note}</div>
      ))}
    </div>
  );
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

  const {
    downloadTasks,
    getDownloadVariants,
    startModelDownload,
    cancelModelDownload,
  } = useModelCatalog();
  const download = isLocal ? null : (downloadTasks.find((d) => d.model_id === modelId) ?? null);
  const isDownloading =
    !!download && (download.status === "downloading" || download.status === "queued");

  useEffect(() => {
    if (isLocal || isDownloading || !remote) return;
    let cancelled = false;
    setVariantsLoading(true);
    getDownloadVariants(remote.id)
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
  }, [remote, isLocal, isDownloading, getDownloadVariants]);

  const handleDownload = async () => {
    if (!remote || !selVariantKey) return;
    try {
      await startModelDownload(remote, selVariantKey);
    } catch (e) {
      setError(getErrorMessage(e, "Download failed"));
    }
  };

  const handleCancel = async () => {
    if (!modelId) return;
    try {
      await cancelModelDownload(modelId);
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
          {variants.length > 1 && (
            <>
              <label className="model-card__variants-label">Download package</label>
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
                    {variantTitle(v, remote)}
                    {v.compatibility === "no_space" ? " (no space)" : ""}
                  </option>
                ))}
              </select>
            </>
          )}
          {selectedVariant && <VariantSummary remote={remote} variant={selectedVariant} />}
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
        {downloadButtonLabel(selectedVariant)}
      </button>
      {error && <div className="model-card__error">{error}</div>}
    </aside>
  );
}
