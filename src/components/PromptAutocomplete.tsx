/**
 * PromptAutocomplete — WAI-ARIA combobox dropdown for a textarea.
 *
 * Generic: takes items as a prop so stage 1 (variable names) and stage 3
 * (variable values for pinning) can use the same component. DOM focus stays
 * on the textarea; listbox focus is driven by aria-activedescendant.
 */

import { useEffect, useRef, useState } from "react";
import { getCaretCoordinates } from "../lib/caret-position";

export interface AutocompleteItem {
  id: string;
  label: string;
  description?: string;
}

interface Props {
  textarea: HTMLTextAreaElement | null;
  items: AutocompleteItem[];
  open: boolean;
  query: string;
  onSelect: (item: AutocompleteItem) => void;
  onClose: () => void;
}

function filterItems(items: AutocompleteItem[], query: string): AutocompleteItem[] {
  if (!query) return items;
  const q = query.toLowerCase();
  const prefix = items.filter((i) => i.label.toLowerCase().startsWith(q));
  const substring = items.filter(
    (i) => !i.label.toLowerCase().startsWith(q) && i.label.toLowerCase().includes(q),
  );
  return [...prefix, ...substring];
}

export default function PromptAutocomplete({
  textarea,
  items,
  open,
  query,
  onSelect,
  onClose,
}: Props) {
  const [activeIndex, setActiveIndex] = useState(0);
  const [position, setPosition] = useState({ top: 0, left: 0 });
  const listboxRef = useRef<HTMLUListElement | null>(null);

  const filtered = filterItems(items, query);
  const listboxId = "prompt-autocomplete-listbox";

  // Reset active index when query or open state changes.
  useEffect(() => {
    setActiveIndex(0);
  }, [query, open]);

  // Position the dropdown at the caret.
  useEffect(() => {
    if (!open || !textarea) return;
    const caret = getCaretCoordinates(textarea, textarea.selectionStart);
    const rect = textarea.getBoundingClientRect();
    setPosition({
      top: rect.top + caret.top + caret.height - textarea.scrollTop,
      left: rect.left + caret.left - textarea.scrollLeft,
    });
  }, [open, textarea, query]);

  // Keyboard handling — attached to the textarea.
  useEffect(() => {
    if (!open || !textarea) return;
    const handler = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === "ArrowDown") {
        e.preventDefault();
        setActiveIndex((i) => Math.min(i + 1, filtered.length - 1));
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        setActiveIndex((i) => Math.max(i - 1, 0));
      } else if (e.key === "Enter" || e.key === "Tab") {
        if (filtered[activeIndex]) {
          e.preventDefault();
          onSelect(filtered[activeIndex]);
        }
      } else if (e.key === "Escape") {
        e.preventDefault();
        onClose();
      }
    };
    textarea.addEventListener("keydown", handler);
    return () => textarea.removeEventListener("keydown", handler);
  }, [open, textarea, filtered, activeIndex, onSelect, onClose]);

  // Scroll the active option into view.
  useEffect(() => {
    if (!open || !listboxRef.current) return;
    const active = listboxRef.current.querySelector<HTMLLIElement>(
      `[data-index="${activeIndex}"]`,
    );
    active?.scrollIntoView({ block: "nearest" });
  }, [activeIndex, open]);

  // Click-outside closes the dropdown.
  useEffect(() => {
    if (!open) return;
    const handler = (e: MouseEvent) => {
      if (listboxRef.current?.contains(e.target as Node)) return;
      if (e.target === textarea) return;
      onClose();
    };
    document.addEventListener("mousedown", handler);
    return () => document.removeEventListener("mousedown", handler);
  }, [open, textarea, onClose]);

  // Apply ARIA attributes to the textarea when open.
  useEffect(() => {
    if (!textarea) return;
    textarea.setAttribute("role", "combobox");
    textarea.setAttribute("aria-autocomplete", "list");
    textarea.setAttribute("aria-expanded", open ? "true" : "false");
    textarea.setAttribute("aria-controls", listboxId);
    if (open && filtered[activeIndex]) {
      textarea.setAttribute(
        "aria-activedescendant",
        `${listboxId}-${activeIndex}`,
      );
    } else {
      textarea.removeAttribute("aria-activedescendant");
    }
    return () => {
      textarea.removeAttribute("role");
      textarea.removeAttribute("aria-autocomplete");
      textarea.removeAttribute("aria-expanded");
      textarea.removeAttribute("aria-controls");
      textarea.removeAttribute("aria-activedescendant");
    };
  }, [textarea, open, activeIndex, filtered]);

  if (!open || filtered.length === 0) return null;

  return (
    <ul
      ref={listboxRef}
      id={listboxId}
      role="listbox"
      className="prompt-autocomplete"
      style={{ position: "fixed", top: position.top, left: position.left }}
    >
      {filtered.map((item, i) => (
        <li
          key={item.id}
          id={`${listboxId}-${i}`}
          data-index={i}
          role="option"
          aria-selected={i === activeIndex}
          className={`prompt-autocomplete__item ${
            i === activeIndex ? "prompt-autocomplete__item--active" : ""
          }`}
          onMouseDown={(e) => {
            e.preventDefault();
            onSelect(item);
          }}
        >
          <span className="prompt-autocomplete__label">{item.label}</span>
          {item.description && (
            <span className="prompt-autocomplete__desc">{item.description}</span>
          )}
        </li>
      ))}
    </ul>
  );
}
