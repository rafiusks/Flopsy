/**
 * Page-takeover Model Card (detail view) used by both Library and Discover.
 *
 * Two-column scrollable layout. Left: hero gallery + metadata + README.
 * Right: sticky action panel.
 *
 * On open: fires four parallel fetches through a single AbortController.
 * Each section renders independently. README and examples failures hide
 * silently. Escape returns to grid. Focus lands on Back on open and
 * is restored to the originating grid card on close (parent handles that
 * via the same selectedId swap pattern Gallery uses).
 */

import { lazy, Suspense, useEffect, useRef, useState } from "react";
import {
  api,
  RemoteModelInfo,
  LocalModelInfo,
  DownloadTask,
  ExampleImage,
} from "../lib/api";
import ModelCardMetadata from "./ModelCardMetadata";
import ModelCardGallery from "./ModelCardGallery";
import ModelCardActionPanel from "./ModelCardActionPanel";

const ModelCardReadme = lazy(() => import("./ModelCardReadme"));

interface Props {
  remote: RemoteModelInfo | null;
  local: LocalModelInfo | null;
  download: DownloadTask | null;
  backLabel: string;
  onBack: () => void;
  onLoad: () => void;
  onDelete: () => void;
  onDownloadStarted: () => void;
  onDownloadCancelled: () => void;
}

export default function ModelCard({
  remote,
  local,
  download,
  backLabel,
  onBack,
  onLoad,
  onDelete,
  onDownloadStarted,
  onDownloadCancelled,
}: Props) {
  const [readme, setReadme] = useState<string | null>(null);
  const [examples, setExamples] = useState<ExampleImage[]>([]);
  const backRef = useRef<HTMLButtonElement>(null);

  const modelId = remote?.id ?? local?.id ?? "";
  const source = remote?.source ?? "huggingface";
  const displayName = remote?.name ?? local?.id ?? "Model";

  // Focus the Back button on mount so keyboard users can immediately Escape.
  useEffect(() => {
    backRef.current?.focus();
  }, []);

  // Single AbortController for all on-open fetches.
  useEffect(() => {
    if (!modelId) return;
    const controller = new AbortController();

    // README
    api
      .getModelReadme(modelId, source)
      .then((r) => {
        if (controller.signal.aborted) return;
        setReadme(r.readme);
      })
      .catch(() => {
        /* hide silently */
      });

    // Examples
    api
      .getModelExamples(modelId, source)
      .then((r) => {
        if (controller.signal.aborted) return;
        setExamples(r.images);
      })
      .catch(() => {
        /* hide silently */
      });

    return () => {
      controller.abort();
    };
  }, [modelId, source]);

  // Escape returns to grid.
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        onBack();
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [onBack]);

  return (
    <div className="model-card">
      <div className="model-card__header">
        <button
          ref={backRef}
          className="model-card__back"
          onClick={onBack}
          type="button"
        >
          ← {backLabel}
        </button>
        <h1 className="model-card__title">{displayName}</h1>
      </div>

      <div className="model-card__body">
        <div className="model-card__main">
          <ModelCardGallery images={examples} modelName={displayName} />
          <ModelCardMetadata
            remote={remote}
            local={local}
            onCopyRepoId={(id) => {
              navigator.clipboard.writeText(id).catch(() => {});
            }}
          />
          {readme && (
            <Suspense
              fallback={
                <div className="model-card__readme-loading">
                  Loading README…
                </div>
              }
            >
              <ModelCardReadme markdown={readme} />
            </Suspense>
          )}
        </div>
        <div className="model-card__sidebar">
          <ModelCardActionPanel
            remote={remote}
            local={local}
            download={download}
            onLoad={onLoad}
            onDelete={onDelete}
            onDownloadStarted={onDownloadStarted}
            onDownloadCancelled={onDownloadCancelled}
          />
        </div>
      </div>
    </div>
  );
}
