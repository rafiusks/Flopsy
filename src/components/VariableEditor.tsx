/**
 * VariableEditor — two-column list + editor for the Variables sub-tab.
 *
 * Pure presentational. Parent owns the variables array and the CRUD callbacks.
 */

import { useEffect, useState } from "react";
import type { Variable } from "../lib/apiTypes";

interface Props {
  variables: Variable[];
  selectedId: string | null;
  onSelect: (id: string | null) => void;
  onCreate: (name: string, values: string[]) => Promise<unknown>;
  onUpdate: (id: string, patch: { name?: string; values?: string[] }) => Promise<unknown>;
  onRename: (id: string, newName: string) => Promise<unknown>;
  onDelete: (id: string) => Promise<unknown>;
  savedPromptCount?: (variableName: string) => number;
}

const NAME_PATTERN = /^[a-z][a-z0-9_]*$/;

export default function VariableEditor({
  variables,
  selectedId,
  onSelect,
  onCreate,
  onUpdate,
  onRename,
  onDelete,
  savedPromptCount,
}: Props) {
  const [search, setSearch] = useState("");
  const [draftName, setDraftName] = useState("");
  const [draftValues, setDraftValues] = useState<string[]>(["", ""]);
  const [nameError, setNameError] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);

  const selected = variables.find((v) => v.id === selectedId) ?? null;
  const deleteRefCount = confirmDelete && selected
    ? (savedPromptCount?.(selected.name) ?? 0)
    : 0;
  const filtered = variables.filter((v) =>
    v.name.toLowerCase().includes(search.toLowerCase()),
  );

  // Re-sync drafts only when the selected row changes (selectedId), not on
  // every parent re-render — `selected` is derived via find() so it's a new
  // reference each render, which would thrash the drafts mid-edit.
  useEffect(() => {
    if (selected) {
      setDraftName(selected.name);
      setDraftValues(selected.values.length > 0 ? [...selected.values] : [""]);
      setNameError(null);
      setConfirmDelete(false);
    } else {
      setDraftName("");
      setDraftValues(["", ""]);
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedId]);

  const handleNameBlur = async () => {
    if (!selected) return;
    if (draftName === selected.name) return;
    if (!NAME_PATTERN.test(draftName)) {
      setNameError("Lowercase letters, digits, underscores. Must start with a letter.");
      setDraftName(selected.name);
      return;
    }
    try {
      await onRename(selected.id, draftName);
      setNameError(null);
    } catch (e) {
      setNameError(e instanceof Error ? e.message : "Failed to rename");
      setDraftName(selected.name);
    }
  };

  const handleValueChange = (i: number, value: string) => {
    const next = [...draftValues];
    next[i] = value;
    setDraftValues(next);
  };

  const handleValueBlur = async () => {
    if (!selected) return;
    const cleaned = draftValues.map((v) => v.trim()).filter((v) => v.length > 0);
    if (cleaned.length === 0) return;
    if (JSON.stringify(cleaned) === JSON.stringify(selected.values)) return;
    try {
      await onUpdate(selected.id, { values: cleaned });
    } catch (e) {
      console.error(e);
    }
  };

  const handleCreate = async () => {
    const baseName = "my_variable";
    const unique = variables.some((v) => v.name === baseName)
      ? `${baseName}_${Date.now().toString(36)}`
      : baseName;
    try {
      await onCreate(unique, ["value one", "value two"]);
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

  // Empty library state — teachable moment.
  if (variables.length === 0) {
    return (
      <div className="library__empty">
        <h3>Name once, reuse everywhere.</h3>
        <p>
          Variables are named lists you can drop into any prompt with{" "}
          <code>$name</code>. Then type <code>$</code> in the prompt bar to pick
          one.
        </p>
        <button className="library__cta" onClick={handleCreate}>
          Create your first variable
        </button>
      </div>
    );
  }

  return (
    <div className="variable-editor">
      <aside className="variable-editor__list">
        <input
          className="variable-editor__search"
          placeholder="Search variables..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        {filtered.map((v) => (
          <button
            key={v.id}
            className={`variable-editor__list-item ${
              v.id === selectedId ? "variable-editor__list-item--active" : ""
            }`}
            onClick={() => onSelect(v.id)}
          >
            <span className="variable-editor__name">${v.name}</span>
            <span className="variable-editor__count">{v.values.length} values</span>
          </button>
        ))}
        <button className="variable-editor__new" onClick={handleCreate}>
          + New variable
        </button>
      </aside>

      <section className="variable-editor__pane">
        {!selected && (
          <p className="variable-editor__hint">Select a variable to edit.</p>
        )}
        {selected && (
          <>
            <div className="variable-editor__name-row">
              <span className="variable-editor__prefix">$</span>
              <input
                className="variable-editor__name-input"
                value={draftName}
                onChange={(e) => setDraftName(e.target.value)}
                onBlur={handleNameBlur}
                aria-label="Variable name"
              />
              <button
                className="variable-editor__delete"
                onClick={() => setConfirmDelete(true)}
              >
                Delete
              </button>
            </div>
            {nameError && (
              <p className="variable-editor__error">{nameError}</p>
            )}

            {confirmDelete && (
              <div className="variable-editor__confirm">
                <p>Delete ${selected.name}?</p>
                {deleteRefCount > 0 && (
                  <p className="variable-editor__orphan-warning">
                    {deleteRefCount === 1
                      ? "1 saved prompt references this variable and will have an orphan $reference."
                      : `${deleteRefCount} saved prompts reference this variable and will have orphan $references.`}
                  </p>
                )}
                <button
                  autoFocus
                  className="variable-editor__confirm-cancel"
                  onClick={() => setConfirmDelete(false)}
                >
                  Cancel
                </button>
                <button
                  className="variable-editor__confirm-delete"
                  onClick={handleDelete}
                >
                  Delete
                </button>
              </div>
            )}

            <label className="variable-editor__label">Values</label>
            <ul className="variable-editor__values">
              {draftValues.map((value, i) => (
                <li key={i} className="variable-editor__value-row">
                  <input
                    value={value}
                    onChange={(e) => handleValueChange(i, e.target.value)}
                    onBlur={handleValueBlur}
                    placeholder="Enter value..."
                  />
                  <button
                    onClick={() =>
                      setDraftValues(draftValues.filter((_, j) => j !== i))
                    }
                    aria-label="Remove value"
                  >
                    ×
                  </button>
                </li>
              ))}
              <li>
                <button onClick={() => setDraftValues([...draftValues, ""])}>
                  + Add value
                </button>
              </li>
            </ul>

            <div className="variable-editor__preview">
              <span className="variable-editor__preview-label">
                Expansion preview
              </span>
              <code>
                ${selected.name} &rarr; {"{" + selected.values.join(" | ") + "}"}
              </code>
            </div>
          </>
        )}
      </section>
    </div>
  );
}
