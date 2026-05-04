/**
 * Structured metadata block for the Model Card.
 * Renders above the README. Reads only from props the parent already has —
 * no fetches. Safe to render immediately on Card open.
 */

import { useState } from "react";
import type { RemoteModelInfo, LocalModelInfo } from "../lib/apiTypes";
import { archLabel } from "../lib/formatting";

interface Props {
  remote?: RemoteModelInfo | null;
  local?: LocalModelInfo | null;
  onCopyRepoId?: (id: string) => void;
}

// SDXL fine-tunes (pony/illustrious/noob) get an "(SDXL)" suffix here so the
// metadata block disambiguates them from base SDXL — this annotation only
// makes sense in the detail view.
const SDXL_FINETUNES = new Set(["pony", "illustrious", "noob"]);

function detailedArchLabel(arch: string): string {
  const label = archLabel(arch);
  return SDXL_FINETUNES.has(arch) ? `${label} (SDXL)` : label;
}

const TYPE_LABELS: Record<string, string> = {
  checkpoint: "Checkpoint",
  lora: "LoRA",
  vae: "VAE",
  controlnet: "ControlNet",
  other: "Other",
};

export default function ModelCardMetadata({ remote, local, onCopyRepoId }: Props) {
  const arch = local?.arch ?? remote?.arch ?? "other";
  const type = local?.model_type ?? remote?.model_type ?? "checkpoint";
  const format = local?.format ?? remote?.format ?? null;
  const license = remote?.license ?? null;
  const baseModel = remote?.base_model ?? null;
  const triggerWords = remote?.trigger_words ?? [];
  const modelId = remote?.id ?? local?.id ?? "";
  const author = remote?.author ?? "";

  return (
    <div className="model-card__metadata">
      <dl className="model-card__metadata-grid">
        <dt>Architecture</dt>
        <dd>{detailedArchLabel(arch)}</dd>

        <dt>Type</dt>
        <dd>{TYPE_LABELS[type] ?? type}</dd>

        {format && (<><dt>Format</dt><dd>{format}</dd></>)}
        {baseModel && (<><dt>Base model</dt><dd>{baseModel}</dd></>)}
        {license && (<><dt>License</dt><dd>{license}</dd></>)}
        {author && (<><dt>Author</dt><dd>{author}</dd></>)}

        <dt>Repo ID</dt>
        <dd className="model-card__repo-id">
          <code>{modelId}</code>
          <button
            type="button"
            className="model-card__copy-btn"
            onClick={() => onCopyRepoId?.(modelId)}
            aria-label="Copy repo id"
          >
            Copy
          </button>
        </dd>
      </dl>

      {triggerWords.length > 0 && (
        <TriggerWordsRow words={triggerWords} />
      )}
    </div>
  );
}

function TriggerWordsRow({ words }: { words: string[] }) {
  const [copied, setCopied] = useState<string | null>(null);

  const handleCopy = async (word: string) => {
    try {
      await navigator.clipboard.writeText(word);
      setCopied(word);
      setTimeout(() => setCopied((c) => (c === word ? null : c)), 1200);
    } catch {
      // Clipboard denied — silent
    }
  };

  const handleCopyAll = async () => {
    try {
      await navigator.clipboard.writeText(words.join(", "));
      setCopied("__all__");
      setTimeout(() => setCopied((c) => (c === "__all__" ? null : c)), 1200);
    } catch {
      // ignore
    }
  };

  return (
    <div className="model-card__triggers">
      <div className="model-card__triggers-header">
        <span className="model-card__triggers-label">Trigger words</span>
        <button
          type="button"
          className="model-card__triggers-copy-all"
          onClick={handleCopyAll}
        >
          {copied === "__all__" ? "Copied!" : "Copy all"}
        </button>
      </div>
      <div className="model-card__triggers-chips">
        {words.map((w) => (
          <button
            key={w}
            type="button"
            className="model-card__trigger-chip"
            onClick={() => handleCopy(w)}
            aria-label={`Copy "${w}"`}
          >
            {copied === w ? "Copied!" : w}
          </button>
        ))}
      </div>
    </div>
  );
}
