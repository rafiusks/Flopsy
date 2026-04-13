/**
 * Page-takeover Model Card (detail view) used by both Library and Discover.
 *
 * Two-column scrollable layout. Left: hero gallery + metadata + README.
 * Right: sticky action panel.
 *
 * On open: fires README + examples in parallel. Each section renders
 * independently and failures hide silently. Escape returns to grid. Focus
 * lands on Back on open and is restored to the originating grid card on
 * close (parent handles that via the same selectedId swap pattern Gallery
 * uses).
 */

import { lazy, Suspense, useEffect, useRef, useState } from "react";
import {
  api,
  RemoteModelInfo,
  LocalModelInfo,
  ExampleImage,
} from "../lib/api";
import ModelCardMetadata from "./ModelCardMetadata";
import ModelCardGallery from "./ModelCardGallery";
import ModelCardActionPanel from "./ModelCardActionPanel";

const ModelCardReadme = lazy(() => import("./ModelCardReadme"));

interface Props {
  remote: RemoteModelInfo | null;
  local: LocalModelInfo | null;
  backLabel: string;
  onBack: () => void;
  onLoad: () => void;
  onDelete: () => void;
}

export default function ModelCard({
  remote,
  local,
  backLabel,
  onBack,
  onLoad,
  onDelete,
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

  // README + examples fire in parallel on open. The `cancelled` flag is set
  // on unmount (or model switch) so a late-arriving response can't write into
  // a stale state slot. The api client doesn't expose an AbortSignal yet, so
  // the in-flight HTTP request itself still completes — we only suppress the
  // setState.
  useEffect(() => {
    if (!modelId) return;
    let cancelled = false;

    api
      .getModelReadme(modelId, source)
      .then((r) => {
        if (!cancelled) setReadme(r.readme);
      })
      .catch(() => {
        /* hide silently */
      });

    api
      .getModelExamples(modelId, source)
      .then((r) => {
        if (!cancelled) setExamples(r.images);
      })
      .catch(() => {
        /* hide silently */
      });

    return () => {
      cancelled = true;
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
            onLoad={onLoad}
            onDelete={onDelete}
          />
        </div>
      </div>
    </div>
  );
}
