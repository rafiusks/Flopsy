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

function CompatBadge({ level, vram, modelVram }: { level: string; vram: number; modelVram: number }) {
  if (level === "full") {
    return <span className="mbrowser__badge mbrowser__badge--full">✓ Full GPU Offload</span>;
  }
  if (level === "compatible") {
    return <span className="mbrowser__badge mbrowser__badge--compatible">⚡ Compatible</span>;
  }
  if (level === "tight") {
    return <span className="mbrowser__badge mbrowser__badge--tight">⚠ Tight Fit</span>;
  }
  if (level === "incompatible") {
    return (
      <span className="mbrowser__badge mbrowser__badge--incompatible">
        ⛔ Needs {formatMB(modelVram - vram)} more VRAM
      </span>
    );
  }
  return <span className="mbrowser__badge mbrowser__badge--unknown">? Unknown requirements</span>;
}

function FeaturedBadge({ badge }: { badge: string }) {
  if (!badge) return null;
  return <span className="mbrowser__featured-badge">{badge}</span>;
}

function SourceTag({ source }: { source: string }) {
  const labels: Record<string, string> = {
    featured: "★ Featured",
    huggingface: "🤗 HuggingFace",
    civitai: "🎨 Civitai",
  };
  return <span className="mbrowser__source-tag">{labels[source] || source}</span>;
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
    const searchFn = source === "civitai" ? api.searchCivitai : api.searchHuggingFace;
    searchFn(query)
      .then((results) => {
        setSearchResults(results);
        setLoading(false);
      })
      .catch(() => {
        setSearchResults([]);
        setLoading(false);
      });
  }, []);

  const handleSearchInput = (query: string) => {
    setSearchQuery(query);
    clearTimeout(searchTimer.current);
    searchTimer.current = setTimeout(() => doSearch(query, searchSource), 400);
  };

  const handleSourceSwitch = (source: SearchSource) => {
    setSearchSource(source);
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
            {!loading && tab === "search" && !searchQuery.trim() && (
              <div className="mbrowser__empty">
                Type to search {searchSource === "huggingface" ? "HuggingFace" : "Civitai"}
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
                  onClick={() => setSelectedDetail(model)}
                >
                  <div className="mbrowser__model-item-header">
                    <span className="mbrowser__model-item-name">{model.name}</span>
                    <div className="mbrowser__model-item-badges">
                      {model.is_featured && model.featured_badge && (
                        <FeaturedBadge badge={model.featured_badge} />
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

          {detail && (
            <>
              <p className="mbrowser__detail-id">{detail.id}</p>
              <p className="mbrowser__detail-desc">{detail.description}</p>

              {/* Metadata tags */}
              <div className="mbrowser__meta-tags">
                <SourceTag source={detail.source} />
                {detail.default_width > 0 && (
                  <span className="mbrowser__meta-tag">
                    {detail.default_width}×{detail.default_height}
                  </span>
                )}
                {detail.default_steps > 0 && (
                  <span className="mbrowser__meta-tag">Steps {detail.default_steps}</span>
                )}
                {detail.size_mb > 0 && (
                  <span className="mbrowser__meta-tag">📦 {formatMB(detail.size_mb)}</span>
                )}
                {detail.tags.slice(0, 4).map((t) => (
                  <span key={t} className="mbrowser__meta-tag">{t}</span>
                ))}
              </div>

              {/* Stats row */}
              {(detail.likes > 0 || detail.downloads > 0) && (
                <div className="mbrowser__stats-row">
                  {detail.likes > 0 && <span>♥ {formatNumber(detail.likes)} likes</span>}
                  {detail.downloads > 0 && <span>↓ {formatNumber(detail.downloads)} downloads</span>}
                  {detail.author && <span>by {detail.author}</span>}
                </div>
              )}

              {/* Hardware compatibility */}
              {(detail.min_vram_mb > 0 || detail.recommended_vram_mb > 0) && (
                <div className="mbrowser__compat-section">
                  <h3>Hardware Compatibility</h3>
                  <div className="mbrowser__compat-details">
                    <div className="mbrowser__compat-row">
                      <span>Minimum VRAM</span>
                      <span>{formatMB(detail.min_vram_mb)}</span>
                    </div>
                    <div className="mbrowser__compat-row">
                      <span>Recommended VRAM</span>
                      <span>{formatMB(detail.recommended_vram_mb)}</span>
                    </div>
                    {hardware && (
                      <div className="mbrowser__compat-row">
                        <span>Your VRAM</span>
                        <span>{formatMB(vram)}</span>
                      </div>
                    )}
                  </div>
                  <CompatBadge
                    level={detail.compatibility}
                    vram={vram}
                    modelVram={detail.recommended_vram_mb}
                  />
                </div>
              )}

              {/* Action button — download states take priority over is_local */}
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
                    {/* File-level progress */}
                    {detailDownload.files.length > 0 && (
                      <div className="mbrowser__file-list">
                        {detailDownload.files.map((f) => (
                          <div
                            key={f.filename}
                            className={`mbrowser__file-row mbrowser__file-row--${f.status}`}
                          >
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
                    <button
                      className="mbrowser__cancel-btn"
                      onClick={() => handleCancelDownload(detail.id)}
                    >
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
                    <button
                      className="mbrowser__download-btn"
                      onClick={() => handleDownload(detail)}
                    >
                      Retry Download
                    </button>
                  </div>
                ) : detailDownload?.status === "completed" || detail.is_local ? (
                  <button
                    className="mbrowser__select-btn"
                    onClick={() => {
                      onSelect({
                        id: detail.id,
                        name: detail.name,
                        description: detail.description,
                        category: detail.tags[0] || "general",
                        min_vram_mb: detail.min_vram_mb,
                        recommended_vram_mb: detail.recommended_vram_mb,
                        compatibility: detail.compatibility === "unknown" ? "compatible" : detail.compatibility as any,
                        default_width: detail.default_width,
                        default_height: detail.default_height,
                        default_steps: detail.default_steps,
                      });
                      onClose();
                    }}
                  >
                    Load {detail.name}
                  </button>
                ) : (
                  <div className="mbrowser__download-options">
                    <h3>Download Options</h3>
                    {variantsLoading ? (
                      <div className="mbrowser__loading">Loading variants...</div>
                    ) : variants.length > 0 ? (
                      <>
                        <div className="mbrowser__variant-list">
                          {variants.map((v) => (
                            <button
                              key={v.key}
                              className={`mbrowser__variant-card ${
                                selectedVariant === v.key ? "mbrowser__variant-card--selected" : ""
                              }`}
                              onClick={() => setSelectedVariant(v.key)}
                            >
                              <span className={`mbrowser__variant-format mbrowser__variant-format--${v.format}`}>
                                {v.precision.toUpperCase()}
                              </span>
                              <span className="mbrowser__variant-label">{v.label}</span>
                              <span className="mbrowser__variant-size">{formatMB(v.total_size_mb)}</span>
                              {v.compatibility === "no_space" ? (
                                <span className="mbrowser__variant-compat mbrowser__variant-compat--no-space">
                                  Not enough disk space
                                </span>
                              ) : v.is_recommended ? (
                                <span className="mbrowser__variant-compat mbrowser__variant-compat--rec">
                                  Recommended
                                </span>
                              ) : null}
                            </button>
                          ))}
                        </div>
                        <button
                          className="mbrowser__download-btn"
                          onClick={() => handleDownload(detail, selectedVariant ?? undefined)}
                          disabled={
                            detail.compatibility === "incompatible" ||
                            !selectedVariant ||
                            variants.find((v) => v.key === selectedVariant)?.compatibility === "no_space"
                          }
                        >
                          {detail.compatibility === "incompatible"
                            ? "Not compatible with your hardware"
                            : `Download ${detail.name}`}
                        </button>
                      </>
                    ) : detail.source === "civitai" ? (
                      <button
                        className="mbrowser__download-btn"
                        onClick={() => handleDownload(detail)}
                        disabled={detail.compatibility === "incompatible"}
                      >
                        {detail.compatibility === "incompatible"
                          ? "Not compatible with your hardware"
                          : `Download ${detail.name}${detail.size_mb > 0 ? ` (${formatMB(detail.size_mb)})` : ""}`}
                      </button>
                    ) : (
                      <div className="mbrowser__loading">No download options available</div>
                    )}
                  </div>
                )}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
