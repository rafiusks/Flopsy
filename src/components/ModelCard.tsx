/**
 * Page-takeover Model Card (detail view) used by both Library and Discover.
 *
 * Two-column scrollable layout. Left: hero gallery + metadata + README.
 * Right: sticky action panel.
 *
 * On open: loads README + examples through the model catalog domain hook.
 * Each section renders
 * independently and failures hide silently. Escape returns to grid. Focus
 * lands on Back on open and is restored to the originating grid card on
 * close (parent handles that via the same selectedId swap pattern Gallery
 * uses).
 */

import { lazy, Suspense, useEffect, useRef } from "react";
import type {
  RemoteModelInfo,
  LocalModelInfo,
} from "../lib/apiTypes";
import { useModelDetailContent } from "../hooks/useModelDetailContent";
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
  const backRef = useRef<HTMLButtonElement>(null);

  const modelId = remote?.id ?? local?.id ?? "";
  const source = remote?.source ?? "huggingface";
  const displayName = remote?.name ?? local?.id ?? "Model";
  const { readme, examples } = useModelDetailContent({ modelId, source });

  // Focus the Back button on mount so keyboard users can immediately Escape.
  useEffect(() => {
    backRef.current?.focus();
  }, []);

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
              <ModelCardReadme markdown={readme} modelId={modelId} source={source} />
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
