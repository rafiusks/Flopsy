/**
 * ModelBrowser — browse, search, and download models.
 *
 * Two modes:
 *   "featured" — curated list of proven models (default view)
 *   "search"   — live search across HuggingFace + Civitai
 *
 * Shows compatibility badges, download progress, and local status.
 */

import { useState, useEffect, useCallback, useRef } from "react";
import { api, RemoteModelInfo, DownloadTask, DownloadVariant, HardwareProfile, ModelInfo } from "../lib/api";

type Tab = "featured" | "search";
type SearchSource = "huggingface" | "civitai";

interface Props {
  hardware: HardwareProfile | null;
  onSelect: (model: ModelInfo) => void;
  isOpen: boolean;
  onClose: () => void;
}

function formatMB(mb: number): string {
  if (mb >= 1024) return `${(mb / 1024).toFixed(1)} GB`;
  if (mb > 0) return `${mb} MB`;
  return "—";
}

function formatNumber(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}K`;
  return String(n);
}

function FeaturedBadge({ badge }: { badge: string }) {
  if (!badge) return null;
  return <span className="mbrowser__featured-badge">{badge}</span>;
}

function CompatSummary({ level, vram, hardware }: {
  level: string; vram: number; hardware: HardwareProfile | null
}) {
  const device = hardware?.gpus?.[0]?.name || "your device";
  const configs: Record<string, { icon: string; msg: string; cls: string }> = {
    full: { icon: "✓", msg: `Runs great on ${device}`, cls: "full" },
    compatible: { icon: "⚡", msg: `Compatible with ${device}`, cls: "compatible" },
    tight: { icon: "⚠", msg: `Tight fit — may be slow on ${device}`, cls: "tight" },
    incompatible: { icon: "⛔", msg: `Needs more VRAM than ${device} has (${formatMB(vram)} available)`, cls: "incompatible" },
  };
  const c = configs[level];
  if (!c) return null;
  return (
    <div className={`mbrowser__compat-summary mbrowser__compat-summary--${c.cls}`}>
      <span className="mbrowser__compat-icon">{c.icon}</span>
      <span>{c.msg}</span>
    </div>
  );
}


export default function ModelBrowser({
  hardware,
  onSelect,
  isOpen,
  onClose,
}: Props) {
  const [tab, setTab] = useState<Tab>("featured");
  const [searchSource, setSearchSource] = useState<SearchSource>("huggingface");
  const [searchQuery, setSearchQuery] = useState("");
  const [featured, setFeatured] = useState<RemoteModelInfo[]>([]);
  const [searchResults, setSearchResults] = useState<RemoteModelInfo[]>([]);
  const [selectedDetail, setSelectedDetail] = useState<RemoteModelInfo | null>(null);
  const [filterCompat, setFilterCompat] = useState(false);
  const [loading, setLoading] = useState(false);
  const [downloads, setDownloads] = useState<DownloadTask[]>([]);
  const [variants, setVariants] = useState<DownloadVariant[]>([]);
  const [selectedVariant, setSelectedVariant] = useState<string | null>(null);
  const [variantsLoading, setVariantsLoading] = useState(false);
  const [diskUsage, setDiskUsage] = useState<{ flopsy_mb: number; hf_cache_mb: number; total_mb: number } | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [brokenThumbs, setBrokenThumbs] = useState<Set<string>>(new Set());
  const [heroImgError, setHeroImgError] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);
  const searchTimer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const pollTimer = useRef<ReturnType<typeof setInterval>>(undefined);

  const vram = hardware?.best_vram_mb ?? 0;

  // Fetch variants when selecting a non-local HuggingFace model
  useEffect(() => {
    if (!selectedDetail || selectedDetail.is_local || selectedDetail.source === "civitai") {
      setVariants([]);
      setSelectedVariant(null);
      return;
    }
    setVariantsLoading(true);
    api.getVariants(selectedDetail.id)
      .then((v) => {
        setVariants(v);
        const rec = v.find((x) => x.is_recommended);
        setSelectedVariant(rec?.key ?? v[0]?.key ?? null);
      })
      .catch(() => setVariants([]))
      .finally(() => setVariantsLoading(false));
  }, [selectedDetail?.id, selectedDetail?.is_local]);

  // Fetch disk usage when selecting a local model
  useEffect(() => {
    if (!selectedDetail || !selectedDetail.is_local) {
      setDiskUsage(null);
      return;
    }
    api.getModelDiskUsage(selectedDetail.id)
      .then(setDiskUsage)
      .catch(() => setDiskUsage(null));
  }, [selectedDetail?.id, selectedDetail?.is_local]);

  // Load featured models on mount
  useEffect(() => {
    if (isOpen) {
      api.getFeaturedModels()
        .then(setFeatured)
        .catch(() => {});
    }
  }, [isOpen]);

  // Poll download status, refresh featured when a download completes
  useEffect(() => {
    if (!isOpen) return;
    const poll = () => {
      api.getDownloads().then((dl) => {
        // If any download just completed, refresh featured to update is_local
        const hadActive = downloads.some((d) => d.status === "downloading");
        const nowDone = dl.every((d) => d.status !== "downloading");
        if (hadActive && nowDone) {
          api.getFeaturedModels().then(setFeatured).catch(() => {});
        }
        setDownloads(dl);
      }).catch(() => {});
    };
    poll();
    pollTimer.current = setInterval(poll, 2000);
    return () => clearInterval(pollTimer.current);
  }, [isOpen, downloads]);

  // Debounced search
  const doSearch = useCallback((query: string, source: SearchSource) => {
    if (!query.trim()) {
      setSearchResults([]);
      return;
    }
    setLoading(true);
    setSearchError(null);
    const searchFn = source === "civitai" ? api.searchCivitai : api.searchHuggingFace;
    searchFn(query)
      .then((results) => {
        setSearchResults(results);
        setLoading(false);
      })
      .catch((err) => {
        setSearchResults([]);
        setLoading(false);
        const msg = err instanceof Error ? err.message : String(err);
        if (msg.includes("451") || msg.toLowerCase().includes("region")) {
          setSearchError("Civitai is not available in your region. Use a VPN to access Civitai models.");
        } else {
          setSearchError(msg);
        }
      });
  }, []);

  const handleSearchInput = (query: string) => {
    setSearchQuery(query);
    clearTimeout(searchTimer.current);
    searchTimer.current = setTimeout(() => doSearch(query, searchSource), 400);
  };

  const handleSourceSwitch = (source: SearchSource) => {
    setSearchSource(source);
    setSearchError(null);
    if (searchQuery.trim()) {
      doSearch(searchQuery, source);
    }
  };

  const handleDownload = async (model: RemoteModelInfo, variant?: string) => {
    try {
      await api.startDownload(
        model.id,
        model.source === "civitai" ? "civitai" : "huggingface",
        model.name,
        model.source === "civitai" ? model.download_url : "",
        variant || "fp16_safetensors",
      );
      // Refresh downloads
      const dl = await api.getDownloads();
      setDownloads(dl);
    } catch (e) {
      console.error("Download failed:", e);
    }
  };

  const handleCancelDownload = async (modelId: string) => {
    try {
      await api.cancelDownload(modelId);
      const dl = await api.getDownloads();
      setDownloads(dl);
    } catch (e) {
      console.error("Cancel failed:", e);
    }
  };

  if (!isOpen) return null;

  const models = tab === "featured" ? featured : searchResults;
  const filtered = models.filter((m) => {
    if (tab === "featured" && searchQuery) {
      const q = searchQuery.toLowerCase();
      if (
        !m.name.toLowerCase().includes(q) &&
        !m.description.toLowerCase().includes(q) &&
        !m.tags.some((t) => t.toLowerCase().includes(q))
      )
        return false;
    }
    if (filterCompat && m.compatibility === "incompatible") return false;
    return true;
  });

  const detail = selectedDetail || filtered[0] || null;
  const detailDownload = detail
    ? downloads.find((d) => d.model_id === detail.id)
    : null;

  return (
    <div className="mbrowser__overlay">
      <div className="mbrowser">
        {/* Left panel */}
        <div className="mbrowser__list-panel">
          {/* Tab bar */}
          <div className="mbrowser__tabs">
            <button
              className={`mbrowser__tab ${tab === "featured" ? "mbrowser__tab--active" : ""}`}
              onClick={() => setTab("featured")}
            >
              ★ Featured
            </button>
            <button
              className={`mbrowser__tab ${tab === "search" ? "mbrowser__tab--active" : ""}`}
              onClick={() => setTab("search")}
            >
              🔍 Search
            </button>
          </div>

          {/* Search input */}
          <input
            type="text"
            className="mbrowser__search"
            placeholder={
              tab === "featured"
                ? "Filter featured models..."
                : `Search ${searchSource === "huggingface" ? "HuggingFace" : "Civitai"}...`
            }
            value={searchQuery}
            onChange={(e) => handleSearchInput(e.target.value)}
            autoFocus
          />

          {/* Source toggle (search tab only) */}
          {tab === "search" && (
            <div className="mbrowser__source-toggle">
              <button
                className={`mbrowser__source-btn ${searchSource === "huggingface" ? "mbrowser__source-btn--active" : ""}`}
                onClick={() => handleSourceSwitch("huggingface")}
              >
                🤗 HuggingFace
              </button>
              <button
                className={`mbrowser__source-btn ${searchSource === "civitai" ? "mbrowser__source-btn--active" : ""}`}
                onClick={() => handleSourceSwitch("civitai")}
              >
                🎨 Civitai
              </button>
            </div>
          )}

          {/* Filters */}
          <div className="mbrowser__filters">
            <label className="mbrowser__filter-toggle">
              <input
                type="checkbox"
                checked={filterCompat}
                onChange={(e) => setFilterCompat(e.target.checked)}
              />
              <span>Compatible only</span>
            </label>
            <span className="mbrowser__filter-count">
              {filtered.length} model{filtered.length !== 1 ? "s" : ""}
            </span>
          </div>

          {/* Model list */}
          <div className="mbrowser__model-list">
            {loading && (
              <div className="mbrowser__loading">Searching...</div>
            )}
            {!loading && tab === "search" && !searchQuery.trim() && !searchError && (
              <div className="mbrowser__empty">
                Type to search {searchSource === "huggingface" ? "HuggingFace" : "Civitai"}
              </div>
            )}
            {!loading && searchError && (
              <div className="mbrowser__empty mbrowser__empty--error">
                {searchError}
              </div>
            )}
            {!loading && filtered.map((model) => {
              const dl = downloads.find((d) => d.model_id === model.id);
              return (
                <button
                  key={model.id}
                  className={`mbrowser__model-item ${
                    detail?.id === model.id ? "mbrowser__model-item--active" : ""
                  } ${model.compatibility === "incompatible" ? "mbrowser__model-item--disabled" : ""}`}
                  onClick={() => { setSelectedDetail(model); setHeroImgError(false); }}
                >
                  <div className="mbrowser__model-item-row">
                    {brokenThumbs.has(model.id)
                      ? <div className="mbrowser__thumb-placeholder" />
                      : <img
                          className="mbrowser__model-thumb"
                          src={`http://127.0.0.1:18423/api/models/preview?model_id=${encodeURIComponent(model.id)}`}
                          alt=""
                          loading="lazy"
                          onError={() => setBrokenThumbs(prev => new Set(prev).add(model.id))}
                        />
                    }
                    <div className="mbrowser__model-item-content">
                      <div className="mbrowser__model-item-header">
                        <span className="mbrowser__model-item-name">{model.name}</span>
                        <div className="mbrowser__model-item-badges">
                          {model.is_featured && model.featured_badge && (
                            <FeaturedBadge badge={model.featured_badge} />
                          )}
                          {model.arch === "flux" && (
                            <span className="mbrowser__badge mbrowser__badge--mlx">MLX</span>
                          )}
                          {model.is_local && (
                            <span className="mbrowser__local-badge">● Local</span>
                          )}
                        </div>
                      </div>
                      <p className="mbrowser__model-item-desc">
                        {model.description.substring(0, 80)}
                        {model.description.length > 80 ? "..." : ""}
                      </p>
                      <div className="mbrowser__model-item-meta">
                        {model.author && (
                          <span className="mbrowser__model-item-author">{model.author}</span>
                        )}
                        {model.size_mb > 0 && (
                          <span className="mbrowser__model-item-size">{formatMB(model.size_mb)}</span>
                        )}
                        {model.downloads > 0 && (
                          <span className="mbrowser__model-item-dl">↓ {formatNumber(model.downloads)}</span>
                        )}
                      </div>
                    </div>
                  </div>
                  {/* Download progress bar */}
                  {dl && dl.status === "downloading" && (
                    <div className="mbrowser__dl-progress">
                      <div
                        className="mbrowser__dl-progress-bar"
                        style={{ width: `${(dl.progress * 100).toFixed(0)}%` }}
                      />
                    </div>
                  )}
                </button>
              );
            })}
          </div>
        </div>

        {/* Right: detail panel */}
        <div className="mbrowser__detail-panel">
          <div className="mbrowser__detail-header">
            <h2>{detail?.name || "Select a model"}</h2>
            <button className="mbrowser__close" onClick={onClose}>×</button>
          </div>

          {detail && (() => {
            const selVariant = variants.find((v) => v.key === selectedVariant);
            const selectModel = () => {
              onSelect({
                id: detail.id,
                name: detail.name,
                description: detail.description,
                category: detail.tags[0] || "general",
                arch: detail.arch || "sd",
                min_vram_mb: detail.min_vram_mb,
                recommended_vram_mb: detail.recommended_vram_mb,
                compatibility: detail.compatibility === "unknown" ? "compatible" : detail.compatibility as "full" | "compatible" | "tight" | "incompatible",
                default_width: detail.default_width,
                default_height: detail.default_height,
                default_steps: detail.default_steps,
                fast_gen: detail.fast_gen ?? false,
                default_guidance_scale: detail.default_guidance_scale ?? 7.5,
                min_steps: detail.min_steps ?? 1,
                max_steps: detail.max_steps ?? 150,
              });
              onClose();
            };

            return (
              <>
                {/* Author */}
                {detail.author && (
                  <p className="mbrowser__detail-author">by {detail.author}</p>
                )}

                {/* Hero preview image */}
                {!heroImgError && (
                  <div className="mbrowser__detail-hero">
                    <img
                      src={`http://127.0.0.1:18423/api/models/preview?model_id=${encodeURIComponent(detail.id)}`}
                      alt={`${detail.name} sample output`}
                      className="mbrowser__detail-hero-img"
                      onError={() => setHeroImgError(true)}
                    />
                  </div>
                )}

                {/* Description */}
                <p className="mbrowser__detail-desc">{detail.description}</p>

                {/* Stats (subtle) */}
                {(detail.likes > 0 || detail.downloads > 0) && (
                  <div className="mbrowser__stats-row">
                    {detail.likes > 0 && <span>♥ {formatNumber(detail.likes)}</span>}
                    {detail.downloads > 0 && <span>↓ {formatNumber(detail.downloads)}</span>}
                  </div>
                )}

                {/* Compatibility one-liner */}
                <CompatSummary level={detail.compatibility} vram={vram} hardware={hardware} />

                {/* Action area */}
                <div className="mbrowser__actions">
                  {detailDownload?.status === "downloading" ? (
                    <div className="mbrowser__download-status">
                      <div className="mbrowser__download-info">
                        <span>Downloading... {(detailDownload.progress * 100).toFixed(0)}%</span>
                        {detailDownload.speed_mbps > 0 && (
                          <span className="mbrowser__download-speed">
                            {detailDownload.speed_mbps.toFixed(1)} MB/s
                          </span>
                        )}
                      </div>
                      <div className="mbrowser__dl-progress mbrowser__dl-progress--large">
                        <div
                          className="mbrowser__dl-progress-bar"
                          style={{ width: `${(detailDownload.progress * 100).toFixed(0)}%` }}
                        />
                      </div>
                      {detailDownload.files.length > 0 && (
                        <div className="mbrowser__file-list">
                          {detailDownload.files.map((f) => (
                            <div key={f.filename} className={`mbrowser__file-row mbrowser__file-row--${f.status}`}>
                              <span className="mbrowser__file-status">
                                {f.status === "completed" ? "✓" : f.status === "downloading" ? "↓" : "·"}
                              </span>
                              <span className="mbrowser__file-name">{f.filename}</span>
                              <span className="mbrowser__file-size">
                                {f.size_mb >= 1 ? `${f.size_mb.toFixed(0)} MB` : "<1 MB"}
                              </span>
                            </div>
                          ))}
                        </div>
                      )}
                      <button className="mbrowser__cancel-btn" onClick={() => handleCancelDownload(detail.id)}>
                        Cancel
                      </button>
                    </div>
                  ) : detailDownload?.status === "failed" ? (
                    <div className="mbrowser__download-error">
                      <span className="mbrowser__download-error-msg">
                        ⛔ {detailDownload.error.includes("gated")
                          ? "This model requires HuggingFace authentication. Run: huggingface-cli login"
                          : detailDownload.error.length > 120
                            ? detailDownload.error.substring(0, 120) + "..."
                            : detailDownload.error}
                      </span>
                      <button className="mbrowser__download-btn" onClick={() => handleDownload(detail)}>
                        Retry Download
                      </button>
                    </div>
                  ) : detailDownload?.status === "completed" || detail.is_local ? (
                    <button className="mbrowser__select-btn" onClick={selectModel}>
                      Load {detail.name}
                    </button>
                  ) : (
                    <>
                      {/* Primary download button */}
                      <button
                        className="mbrowser__download-btn"
                        onClick={() => handleDownload(detail, selectedVariant ?? undefined)}
                        disabled={
                          detail.compatibility === "incompatible" ||
                          variantsLoading ||
                          (variants.length > 0 && selVariant?.compatibility === "no_space")
                        }
                      >
                        {detail.compatibility === "incompatible"
                          ? "Not compatible with your hardware"
                          : variantsLoading
                            ? "Checking download options..."
                            : `Download ${detail.name}`}
                      </button>
                      {selVariant ? (
                        <span className="mbrowser__download-subtitle">
                          {selVariant.precision.toUpperCase()} · {formatMB(selVariant.total_size_mb)}
                        </span>
                      ) : !variantsLoading && variants.length === 0 && (
                        <span className="mbrowser__download-subtitle">
                          Default variant (FP16 safetensors)
                        </span>
                      )}
                    </>
                  )}
                </div>

                {/* Storage info + delete (local models only) */}
                {detail.is_local && diskUsage && (
                  <div className="mbrowser__storage">
                    <div className="mbrowser__storage-row">
                      <span>Disk usage</span>
                      <span>{formatMB(diskUsage.total_mb)}</span>
                    </div>
                    {diskUsage.hf_cache_mb > 0 && (
                      <div className="mbrowser__storage-detail">
                        {formatMB(diskUsage.flopsy_mb)} model + {formatMB(diskUsage.hf_cache_mb)} cache
                      </div>
                    )}
                    <button
                      className="mbrowser__delete-btn"
                      disabled={deleting}
                      onClick={async () => {
                        if (!confirm(`Delete ${detail.name}? This removes all model files and cache.`)) return;
                        setDeleting(true);
                        try {
                          await api.deleteLocalModel(detail.id);
                          setSelectedDetail(null);
                          setDiskUsage(null);
                          // Refresh featured list
                          const f = await api.getFeaturedModels();
                          setFeatured(f);
                        } catch (e) {
                          console.error("Delete failed:", e);
                        } finally {
                          setDeleting(false);
                        }
                      }}
                    >
                      {deleting ? "Deleting..." : "Delete Model"}
                    </button>
                  </div>
                )}

                {/* Collapsible: Download Options (only if >1 variant) */}
                {!detail.is_local && !detailDownload && variants.length > 1 && (
                  <details className="mbrowser__collapsible">
                    <summary>Download Options</summary>
                    <div className="mbrowser__variant-list">
                      {variants.map((v) => (
                        <button
                          key={v.key}
                          className={`mbrowser__variant-card ${selectedVariant === v.key ? "mbrowser__variant-card--selected" : ""}`}
                          onClick={() => setSelectedVariant(v.key)}
                        >
                          <span className={`mbrowser__variant-format mbrowser__variant-format--${v.format}`}>
                            {v.precision.toUpperCase()}
                          </span>
                          <span className="mbrowser__variant-label">{v.label}</span>
                          <span className="mbrowser__variant-size">{formatMB(v.total_size_mb)}</span>
                          {v.is_recommended && (
                            <span className="mbrowser__variant-compat mbrowser__variant-compat--rec">Recommended</span>
                          )}
                        </button>
                      ))}
                    </div>
                  </details>
                )}

                {/* Collapsible: Details */}
                <details className="mbrowser__collapsible">
                  <summary>Details</summary>
                  <div className="mbrowser__details-content">
                    <div className="mbrowser__detail-row"><span>Repo</span><span>{detail.id}</span></div>
                    <div className="mbrowser__detail-row"><span>Resolution</span><span>{detail.default_width}×{detail.default_height}</span></div>
                    <div className="mbrowser__detail-row"><span>Steps</span><span>{detail.default_steps}</span></div>
                    {detail.min_vram_mb > 0 && (
                      <div className="mbrowser__detail-row"><span>Min VRAM</span><span>{formatMB(detail.min_vram_mb)}</span></div>
                    )}
                    {detail.recommended_vram_mb > 0 && (
                      <div className="mbrowser__detail-row"><span>Rec VRAM</span><span>{formatMB(detail.recommended_vram_mb)}</span></div>
                    )}
                    {hardware && (
                      <div className="mbrowser__detail-row"><span>Your VRAM</span><span>{formatMB(vram)}</span></div>
                    )}
                    {detail.tags.length > 0 && (
                      <div className="mbrowser__detail-row">
                        <span>Tags</span>
                        <span>{detail.tags.join(", ")}</span>
                      </div>
                    )}
                  </div>
                </details>
              </>
            );
          })()}
        </div>
      </div>
    </div>
  );
}
