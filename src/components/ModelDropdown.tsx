/**
 * ModelDropdown — custom combobox replacing native select.
 *
 * ARIA: Select-Only Combobox pattern (APG).
 * Trigger is div role="combobox", panel is div role="listbox".
 */

import { useState, useRef, useEffect, useCallback } from "react";
import { ModelInfo } from "../lib/api";
import Icon from "./Icon";

interface Props {
  models: ModelInfo[];
  selectedModel: ModelInfo | null;
  onSelectModel: (model: ModelInfo) => void;
  onBrowseModels: () => void;
}

function compatDotColor(level: string): string {
  const colors: Record<string, string> = {
    full: "#22c55e",
    compatible: "#eab308",
    tight: "#f97316",
    incompatible: "#ef4444",
  };
  return colors[level] || "#6b7280";
}

export default function ModelDropdown({
  models,
  selectedModel,
  onSelectModel,
  onBrowseModels,
}: Props) {
  const [isOpen, setIsOpen] = useState(false);
  const [highlightedIndex, setHighlightedIndex] = useState(-1);
  const containerRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLDivElement>(null);
  const listRef = useRef<HTMLDivElement>(null);

  const selectableModels = models.filter(
    (m) => m.compatibility !== "incompatible"
  );

  const open = useCallback(() => {
    setIsOpen(true);
    const idx = selectableModels.findIndex(
      (m) => m.id === selectedModel?.id
    );
    setHighlightedIndex(idx >= 0 ? idx : 0);
  }, [selectableModels, selectedModel]);

  const close = useCallback(() => {
    setIsOpen(false);
    setHighlightedIndex(-1);
    requestAnimationFrame(() => triggerRef.current?.focus());
  }, []);

  const selectModel = useCallback(
    (model: ModelInfo) => {
      onSelectModel(model);
      close();
    },
    [onSelectModel, close]
  );

  // Close on click-outside (deferred to avoid race with trigger click)
  useEffect(() => {
    if (!isOpen) return;
    let handler: ((e: MouseEvent) => void) | null = null;
    const id = requestAnimationFrame(() => {
      handler = (e: MouseEvent) => {
        if (!containerRef.current?.contains(e.target as Node)) {
          setIsOpen(false);
          setHighlightedIndex(-1);
        }
      };
      document.addEventListener("mousedown", handler);
    });
    return () => {
      cancelAnimationFrame(id);
      if (handler) document.removeEventListener("mousedown", handler);
    };
  }, [isOpen]);

  // Keyboard navigation
  const handleKeyDown = useCallback(
    (e: React.KeyboardEvent) => {
      if (!isOpen) {
        if (
          e.key === "ArrowDown" ||
          e.key === "Enter" ||
          e.key === " "
        ) {
          e.preventDefault();
          open();
        }
        return;
      }

      switch (e.key) {
        case "ArrowDown":
          e.preventDefault();
          setHighlightedIndex((prev) =>
            prev < selectableModels.length - 1 ? prev + 1 : prev
          );
          break;
        case "ArrowUp":
          e.preventDefault();
          setHighlightedIndex((prev) => (prev > 0 ? prev - 1 : prev));
          break;
        case "Home":
          e.preventDefault();
          setHighlightedIndex(0);
          break;
        case "End":
          e.preventDefault();
          setHighlightedIndex(selectableModels.length - 1);
          break;
        case "Enter":
          e.preventDefault();
          if (
            highlightedIndex >= 0 &&
            highlightedIndex < selectableModels.length
          ) {
            selectModel(selectableModels[highlightedIndex]);
          }
          break;
        case "Escape":
          e.preventDefault();
          close();
          break;
        case "Tab":
          close();
          break;
      }
    },
    [isOpen, open, close, selectModel, highlightedIndex, selectableModels]
  );

  // Scroll highlighted item into view
  useEffect(() => {
    if (!isOpen || highlightedIndex < 0) return;
    const el = listRef.current?.children[highlightedIndex] as
      | HTMLElement
      | undefined;
    el?.scrollIntoView({ block: "nearest" });
  }, [isOpen, highlightedIndex]);

  const highlightedId =
    highlightedIndex >= 0
      ? `model-option-${selectableModels[highlightedIndex]?.id}`
      : undefined;

  return (
    <div className="model-dropdown" ref={containerRef}>
      <div
        className={`model-dropdown__trigger ${isOpen ? "model-dropdown__trigger--open" : ""}`}
        ref={triggerRef}
        role="combobox"
        tabIndex={0}
        aria-haspopup="listbox"
        aria-expanded={isOpen}
        aria-controls="model-listbox"
        aria-activedescendant={highlightedId}
        onClick={() => (isOpen ? close() : open())}
        onKeyDown={handleKeyDown}
      >
        {selectedModel ? (
          <>
            <span
              className="model-dropdown__dot"
              style={{
                backgroundColor: compatDotColor(
                  selectedModel.compatibility
                ),
              }}
            />
            <span className="model-dropdown__name">
              {selectedModel.name}
            </span>
          </>
        ) : (
          <span className="model-dropdown__placeholder">
            Select a model...
          </span>
        )}
        <Icon name="chevron-down" size={14} className="model-dropdown__chevron" />
      </div>

      {isOpen && (
        <div
          className="model-dropdown__panel"
          role="listbox"
          id="model-listbox"
          ref={listRef}
        >
          {selectableModels.length === 0 ? (
            <div className="model-dropdown__empty">
              <p>No models yet</p>
              <button
                className="model-dropdown__browse-btn"
                onClick={() => {
                  close();
                  onBrowseModels();
                }}
              >
                Browse models →
              </button>
            </div>
          ) : (
            <>
              {selectableModels.map((model, i) => (
                <div
                  key={model.id}
                  id={`model-option-${model.id}`}
                  role="option"
                  aria-selected={model.id === selectedModel?.id}
                  className={`model-dropdown__option ${
                    model.id === selectedModel?.id
                      ? "model-dropdown__option--selected"
                      : ""
                  } ${
                    i === highlightedIndex
                      ? "model-dropdown__option--highlighted"
                      : ""
                  }`}
                  onClick={() => selectModel(model)}
                  onMouseEnter={() => setHighlightedIndex(i)}
                >
                  <div className="model-dropdown__option-row">
                    <span
                      className="model-dropdown__dot"
                      style={{
                        backgroundColor: compatDotColor(
                          model.compatibility
                        ),
                      }}
                    />
                    <span className="model-dropdown__option-name">
                      {model.name}
                    </span>
                    {model.compatibility === "full" && (
                      <span className="model-dropdown__local-badge">
                        ✓ Local
                      </span>
                    )}
                  </div>
                  <div className="model-dropdown__option-meta">
                    {model.arch} · {(model.min_vram_mb / 1024).toFixed(1)} GB
                  </div>
                </div>
              ))}
              <button
                className="model-dropdown__browse-link"
                onClick={() => {
                  close();
                  onBrowseModels();
                }}
              >
                Browse all models →
              </button>
            </>
          )}
        </div>
      )}
    </div>
  );
}
