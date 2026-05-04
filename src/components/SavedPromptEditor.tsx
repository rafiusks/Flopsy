import { useEffect, useState } from "react";
import type { SavedPrompt } from "../lib/apiTypes";
import { truncate } from "../lib/formatting";

interface Props {
  prompts: SavedPrompt[];
  selectedId: string | null;
  onSelect: (id: string | null) => void;
  onUpdate: (id: string, patch: { title?: string; prompt?: string; negative_prompt?: string }) => Promise<unknown>;
  onDelete: (id: string) => Promise<unknown>;
  onLoad: (prompt: SavedPrompt) => void;
}

export default function SavedPromptEditor({
  prompts,
  selectedId,
  onSelect,
  onUpdate,
  onDelete,
  onLoad,
}: Props) {
  const [search, setSearch] = useState("");
  const [draftTitle, setDraftTitle] = useState("");
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [copied, setCopied] = useState(false);

  const selected = prompts.find((p) => p.id === selectedId) ?? null;
  const filtered = prompts.filter(
    (p) =>
      p.title.toLowerCase().includes(search.toLowerCase()) ||
      p.prompt.toLowerCase().includes(search.toLowerCase()),
  );

  useEffect(() => {
    if (selected) {
      setDraftTitle(selected.title);
      setConfirmDelete(false);
      setCopied(false);
    } else {
      setDraftTitle("");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedId]);

  const handleTitleBlur = async () => {
    if (!selected) return;
    const trimmed = draftTitle.trim();
    if (!trimmed || trimmed === selected.title) {
      setDraftTitle(selected.title);
      return;
    }
    try {
      await onUpdate(selected.id, { title: trimmed });
    } catch (e) {
      console.error(e);
      setDraftTitle(selected.title);
    }
  };

  const handleCopy = async () => {
    if (!selected) return;
    try {
      await navigator.clipboard.writeText(selected.prompt);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch (e) {
      console.error(e);
    }
  };

  const handleDelete = async () => {
    if (!selected) return;
    try {
      await onDelete(selected.id);
      onSelect(null);
    } catch (e) {
      console.error(e);
    }
  };

  if (prompts.length === 0) {
    return (
      <div className="library__empty">
        <h3>Save prompts you love.</h3>
        <p>
          Use the bookmark button next to Generate to save a prompt with its
          settings. Saved prompts preserve <code>$variables</code> and{" "}
          <code>{"{wildcards}"}</code> as-is.
        </p>
      </div>
    );
  }

  return (
    <div className="saved-prompt-editor">
      <aside className="saved-prompt-editor__list">
        <input
          className="saved-prompt-editor__search"
          placeholder="Search saved prompts..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        {filtered.map((p) => (
          <button
            key={p.id}
            className={`saved-prompt-editor__list-item ${
              p.id === selectedId ? "saved-prompt-editor__list-item--active" : ""
            }`}
            onClick={() => onSelect(p.id)}
          >
            <span className="saved-prompt-editor__item-title">{p.title}</span>
            <span className="saved-prompt-editor__item-preview">
              {truncate(p.prompt, 60)}
            </span>
          </button>
        ))}
      </aside>

      <section className="saved-prompt-editor__pane">
        {!selected && (
          <p className="saved-prompt-editor__hint">Select a prompt to view.</p>
        )}
        {selected && (
          <>
            <div className="saved-prompt-editor__title-row">
              <input
                className="saved-prompt-editor__title-input"
                value={draftTitle}
                onChange={(e) => setDraftTitle(e.target.value)}
                onBlur={handleTitleBlur}
                aria-label="Prompt title"
              />
              <button
                className="saved-prompt-editor__delete"
                onClick={() => setConfirmDelete(true)}
              >
                Delete
              </button>
            </div>

            {confirmDelete && (
              <div className="saved-prompt-editor__confirm">
                <p>Delete &ldquo;{selected.title}&rdquo;?</p>
                <button
                  autoFocus
                  className="saved-prompt-editor__confirm-cancel"
                  onClick={() => setConfirmDelete(false)}
                >
                  Cancel
                </button>
                <button
                  className="saved-prompt-editor__confirm-delete"
                  onClick={handleDelete}
                >
                  Delete
                </button>
              </div>
            )}

            <label className="saved-prompt-editor__label">Prompt</label>
            <div className="saved-prompt-editor__prompt-row">
              <pre className="saved-prompt-editor__prompt-text">
                {selected.prompt}
              </pre>
              <button
                className="saved-prompt-editor__copy"
                onClick={handleCopy}
                title="Copy prompt to clipboard"
              >
                {copied ? "Copied!" : "Copy"}
              </button>
            </div>

            {selected.negative_prompt && (
              <>
                <label className="saved-prompt-editor__label">Negative prompt</label>
                <pre className="saved-prompt-editor__prompt-text saved-prompt-editor__prompt-text--neg">
                  {selected.negative_prompt}
                </pre>
              </>
            )}

            <label className="saved-prompt-editor__label">Settings</label>
            <div className="saved-prompt-editor__pills">
              <span className="saved-prompt-editor__pill">
                {selected.settings.width}x{selected.settings.height}
              </span>
              <span className="saved-prompt-editor__pill">
                {selected.settings.steps} steps
              </span>
              <span className="saved-prompt-editor__pill">
                CFG {selected.settings.guidance_scale}
              </span>
              {selected.settings.seed != null && (
                <span className="saved-prompt-editor__pill">
                  Seed {selected.settings.seed}
                </span>
              )}
              <span className="saved-prompt-editor__pill saved-prompt-editor__pill--model">
                {selected.model_id}
              </span>
            </div>

            <div className="saved-prompt-editor__actions">
              <button
                className="saved-prompt-editor__load"
                onClick={() => onLoad(selected)}
              >
                Load into Generate
              </button>
            </div>
          </>
        )}
      </section>
    </div>
  );
}
