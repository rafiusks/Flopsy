# App Shell Redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Elevate the outer chrome (IconRail, TopBar, HardwareFooter, layout CSS) from functional dark theme to polished desktop app — design tokens, SVG icons, custom model dropdown, surface elevation, and Tauri overlay title bar.

**Architecture:** CSS-first token system (type scale, surfaces, shadows, radii, z-index) applied to existing components, then component rewrites for IconRail (SVG icons + animated indicator), TopBar (custom dropdown replacing native `<select>`), and HardwareFooter (expanded info). Tauri title bar overlay is an isolated step with rollback path. One small backend change adds `available_backends` to the hardware profile.

**Tech Stack:** React 19 + TypeScript, CSS custom properties, inline SVG, Tauri 2 APIs (`@tauri-apps/plugin-os`), Python FastAPI (backend).

**Spec:** `docs/superpowers/specs/2026-04-05-shell-redesign.md`

---

## File Map

| Action | File | Responsibility |
|--------|------|----------------|
| Modify | `src/styles.css` | All design tokens, token migrations, layout shadows, component styles |
| Create | `src/components/Icon.tsx` | Reusable SVG icon component (path data lookup) |
| Modify | `src/components/IconRail.tsx` | SVG icons, animated indicator, separator, aria-current, badge pulse |
| Create | `src/components/ModelDropdown.tsx` | Custom combobox dropdown replacing native `<select>` |
| Modify | `src/components/TopBar.tsx` | Use ModelDropdown, version badge, data-tauri-drag-region, CSS tooltip |
| Modify | `src/components/HardwareFooter.tsx` | Two-group layout, unified memory, dynamic backends |
| Modify | `src/App.tsx` | macOS body class via platform detection |
| Modify | `src/lib/api.ts` | Add `available_backends` to HardwareProfile interface |
| Modify | `backend/flopsy/hardware.py` | Add `available_backends` detection |
| Modify | `backend/flopsy/server.py` | Include `available_backends` in HardwareResponse |
| Modify | `src-tauri/tauri.conf.json` | titleBarStyle, hiddenTitle, trafficLightPosition |
| Modify | `src-tauri/Cargo.toml` | Add tauri-plugin-os dependency |
| Modify | `src-tauri/src/lib.rs` | Register OS plugin |

---

## Task 1: Design Tokens

**Files:**
- Modify: `src/styles.css:7-28` (`:root` block)

- [ ] **Step 1: Add new tokens to `:root`**

Add the following tokens inside the existing `:root` block, after line 27 (`--radius-lg: 12px;`). Do NOT remove or change existing tokens yet — this step is purely additive.

```css
  /* Type scale */
  --font-xs:   0.7rem;
  --font-sm:   0.75rem;
  --font-base: 0.85rem;
  --font-md:   0.95rem;
  --font-lg:   1.15rem;
  --font-xl:   1.5rem;

  /* Surface elevation */
  --bg-surface:   #24243a;
  --bg-surface-2: #2e2e42;

  /* Shadows */
  --shadow-sm: 0 1px 2px rgba(0, 0, 0, 0.3);
  --shadow-md: 0 4px 12px rgba(0, 0, 0, 0.4);
  --shadow-lg: 0 8px 24px rgba(0, 0, 0, 0.5);
  --shadow-up:   0 -1px 2px rgba(0, 0, 0, 0.3);
  --shadow-down: 0 1px 2px rgba(0, 0, 0, 0.3);

  /* Z-index scale */
  --z-canvas:   0;
  --z-panel:    1;
  --z-rail:     2;
  --z-queue:    30;
  --z-dropdown: 50;
  --z-overlay:  100;

  /* Focus */
  --focus-ring: 0 0 0 2px var(--bg-primary), 0 0 0 4px var(--accent);

  /* Borders */
  --border-accent: rgba(139, 92, 246, 0.25);

  /* Radii */
  --radius-md:   8px;
  --radius-full: 99px;
```

- [ ] **Step 2: Update existing token values**

In the same `:root` block, update these existing values:

```css
  --bg-primary: #0c0c10;    /* was #0f0f13 — darker for depth */
  --bg-secondary: #131318;  /* was #16161d */
  --bg-tertiary:  #1c1c26;  /* was #1e1e28 */
  --radius-sm:  4px;        /* was 6px */
```

- [ ] **Step 3: Update the global focus-visible rule**

Replace the existing `:focus-visible` rule (around line 36-39):

```css
/* Old */
:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}

/* New */
:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}
```

- [ ] **Step 4: Verify build**

Run: `npm run build`
Expected: Clean build, no errors. The app should look identical since no tokens are consumed yet (besides the subtle background color shifts).

- [ ] **Step 5: Commit**

```bash
git add src/styles.css
git commit -m "feat(tokens): add type scale, shadows, z-index, focus ring tokens"
```

---

## Task 2: Token Migration — Font Sizes

**Files:**
- Modify: `src/styles.css` (all ~145 `font-size` declarations)

This is mechanical find-and-replace. Apply this mapping to every `font-size` in the file:

| Current values | Replace with |
|---|---|
| `0.58rem`, `0.6rem`, `0.65rem`, `0.68rem` | `var(--font-xs)` |
| `0.7rem`, `0.72rem`, `0.75rem`, `0.78rem` | `var(--font-sm)` |
| `0.8rem`, `0.82rem`, `0.85rem`, `0.88rem` | `var(--font-base)` |
| `0.9rem`, `0.95rem`, `1rem` | `var(--font-md)` |
| `1.1rem`, `1.15rem`, `1.2rem`, `1.3rem` | `var(--font-lg)` |
| `1.4rem`, `1.5rem` | `var(--font-xl)` |
| `10px`, `11px` | `var(--font-xs)` |
| `12px` | `var(--font-sm)` |
| `13px` | `var(--font-base)` |

**Keep raw values** for: `1.8rem`, `2.2rem`, `2.4rem`, `3rem`, `4rem` (decorative one-offs: onboarding mascot, startup rabbit).

- [ ] **Step 1: Migrate all rem-based font sizes**

Work through the file top-to-bottom. For each `font-size: X;` line, replace X with the token from the mapping above. Example: `font-size: 0.78rem;` → `font-size: var(--font-sm);`

- [ ] **Step 2: Migrate all px-based font sizes**

Find and replace the px-based values: `font-size: 10px` → `var(--font-xs)`, `font-size: 11px` → `var(--font-xs)`, `font-size: 12px` → `var(--font-sm)`, `font-size: 13px` → `var(--font-base)`.

- [ ] **Step 3: Verify no raw font-size values remain (except decorative)**

Run: `grep -n 'font-size:' src/styles.css | grep -v 'var(--font-' | grep -v '1.8rem\|2.2rem\|2.4rem\|3rem\|4rem'`
Expected: No output (all migrated except the 5 decorative sizes).

- [ ] **Step 4: Verify build**

Run: `npm run build`
Expected: Clean build.

- [ ] **Step 5: Commit**

```bash
git add src/styles.css
git commit -m "refactor(tokens): migrate all font-size values to type scale tokens"
```

---

## Task 3: Token Migration — Radii, Backgrounds, Surface-2

**Files:**
- Modify: `src/styles.css`

- [ ] **Step 1: Rename `--radius` → `--radius-md`**

In `:root`, remove `--radius: 8px;` (it's now `--radius-md: 8px;` from Task 1). Then find-and-replace all 19 occurrences of `var(--radius)` → `var(--radius-md)` throughout the file.

Run: `grep -c 'var(--radius)' src/styles.css` before (should be ~19) and after (should be 0).

- [ ] **Step 2: Migrate raw `border-radius` values to tokens**

Apply this mapping to the ~77 raw `border-radius` values:

| Current value | Replace with |
|---|---|
| `2px`, `3px`, `4px`, `5px` | `var(--radius-sm)` |
| `6px`, `8px`, `10px` | `var(--radius-md)` |
| `12px`, `14px` | `var(--radius-lg)` |
| `50px`, `99px`, `999px` | `var(--radius-full)` |

**Keep raw:** `50%` (circles), `0 3px 3px 0` and similar directional radii (these are partial-side radii that don't map to a single token).

- [ ] **Step 3: Rename `--surface-2` → `--bg-surface-2`**

Find all 6 occurrences of `var(--surface-2` in the file and replace with `var(--bg-surface-2`. Remove any inline fallback values (e.g., `var(--surface-2, #333)` → `var(--bg-surface-2)`) since the token is now defined.

Run: `grep -c 'surface-2' src/styles.css` — all remaining should be `--bg-surface-2`.

- [ ] **Step 4: Migrate `--bg-hover` and `--bg-input`**

Replace all `var(--bg-hover)` → `var(--bg-surface)` (8 occurrences).
Replace all `var(--bg-input)` → `var(--bg-tertiary)`.
Then remove `--bg-hover` and `--bg-input` from `:root`.

- [ ] **Step 5: Verify build and visual check**

Run: `npm run build`
Expected: Clean build. Open `npm run dev` and spot-check — font sizes should look identical, backgrounds slightly shifted.

- [ ] **Step 6: Commit**

```bash
git add src/styles.css
git commit -m "refactor(tokens): migrate radii, backgrounds, surface-2 to design tokens"
```

---

## Task 4: Background Hierarchy + Shadows + Z-Index

**Files:**
- Modify: `src/styles.css`

- [ ] **Step 1: Apply background and shadow to layout containers**

Update `.app__main` and `.app__section` (around line 77-87):
```css
.app__main {
  display: flex;
  flex: 1;
  overflow: hidden;
  background: var(--bg-primary);
}

.app__section {
  flex: 1;
  overflow: auto;
  background: var(--bg-primary);
}
```

Update `.topbar` (around line 181):
```css
.topbar {
  display: flex;
  align-items: center;
  height: 52px;
  padding: 0 16px;
  background: var(--bg-secondary);
  border-bottom: 1px solid var(--border);
  gap: 16px;
  box-shadow: var(--shadow-down);
  z-index: var(--z-panel);
}
```

Update `.settings-panel` (around line 309) — add shadow and z-index:
```css
  box-shadow: var(--shadow-md);
  z-index: var(--z-panel);
```

Update `.icon-rail` (around line 2478):
```css
.icon-rail {
  width: 56px;
  min-width: 56px;
  background: var(--bg-secondary);
  border-right: 1px solid var(--border-subtle);
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  padding: 8px 0;
  box-shadow: var(--shadow-sm);
  z-index: var(--z-rail);
}
```

Update `.hw-footer` (around line 1171):
```css
.hw-footer {
  display: flex;
  align-items: center;
  height: 28px;
  padding: 0 12px;
  background: var(--bg-secondary);
  border-top: 1px solid var(--border);
  font-size: var(--font-xs);
  color: var(--text-muted);
  gap: 0;
  flex-shrink: 0;
  box-shadow: var(--shadow-up);
  z-index: var(--z-rail);
}
```

- [ ] **Step 2: Migrate all raw z-index values to tokens**

Replace these raw z-index values found in the file:
- `z-index: 10` (icon-rail, line ~2487) → already handled above
- `z-index: 100` (gallery overlay, queue panel) → `z-index: var(--z-overlay)`
- `z-index: 200` (toast, lightbox) → `z-index: var(--z-overlay)` (200 was over-specified; overlay at 100 is sufficient since nothing else competes)
- `z-index: 2` (queue panel) → `z-index: var(--z-queue)`
- `z-index: auto` → keep as-is (explicit reset)

- [ ] **Step 3: Add CSS tooltip base styles**

Add at the end of the SHARED UTILITIES section (or after the `:focus-visible` rules):

```css
/* ── CSS Tooltips ────────────────────────────────────────────── */

[data-tooltip] {
  position: relative;
}

[data-tooltip]::after {
  content: attr(data-tooltip);
  position: absolute;
  bottom: calc(100% + 6px);
  left: 50%;
  transform: translateX(-50%);
  padding: 4px 8px;
  background: var(--bg-surface);
  color: var(--text-primary);
  font-size: var(--font-xs);
  border-radius: var(--radius-sm);
  white-space: nowrap;
  pointer-events: none;
  opacity: 0;
  transition: opacity 0.15s;
  z-index: var(--z-dropdown);
}

[data-tooltip]:hover::after {
  opacity: 1;
}

@media (prefers-reduced-motion: reduce) {
  [data-tooltip]::after {
    transition: none;
  }
}
```

- [ ] **Step 4: Verify build and visual check**

Run: `npm run build`
Expected: Clean build. The app should now have visible depth — panels float above the dark canvas, shadows visible on edges.

- [ ] **Step 5: Commit**

```bash
git add src/styles.css
git commit -m "feat(layout): add surface elevation, shadows, z-index tokens to shell"
```

---

## Task 5: Icon Component

**Files:**
- Create: `src/components/Icon.tsx`

- [ ] **Step 1: Create the Icon component**

```tsx
/**
 * Icon — inline SVG icon component.
 *
 * Maps icon names to SVG path data. 20×20px, 1.5px stroke, no fill.
 * All icons use a 24×24 viewBox for consistent scaling.
 */

const PATHS: Record<string, string[]> = {
  sparkle: [
    "M12 2L14.5 9.5L22 12L14.5 14.5L12 22L9.5 14.5L2 12L9.5 9.5Z",
  ],
  cube: [
    "M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z",
    "M3.27 6.96L12 12.01l8.73-5.05",
    "M12 22.08V12",
  ],
  grid: [
    "M3 3h7v7H3z",
    "M14 3h7v7h-7z",
    "M3 14h7v7H3z",
    "M14 14h7v7h-7z",
  ],
  layers: [
    "M12 2L2 7l10 5 10-5-10-5z",
    "M2 17l10 5 10-5",
    "M2 12l10 5 10-5",
  ],
  "chevron-down": [
    "M6 9l6 6 6-6",
  ],
};

interface IconProps {
  name: string;
  size?: number;
  className?: string;
  /** Set to false for standalone icons that convey meaning without a text label */
  decorative?: boolean;
}

export default function Icon({
  name,
  size = 20,
  className,
  decorative = true,
}: IconProps) {
  const paths = PATHS[name] ?? [];
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      className={className}
      fill="none"
      stroke="currentColor"
      strokeWidth={1.5}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden={decorative ? "true" : undefined}
      role={decorative ? undefined : "img"}
    >
      {paths.map((d, i) => (
        <path key={i} d={d} />
      ))}
    </svg>
  );
}
```

- [ ] **Step 2: Verify build**

Run: `npm run build`
Expected: Clean build (component is created but not imported anywhere yet).

- [ ] **Step 3: Commit**

```bash
git add src/components/Icon.tsx
git commit -m "feat: add Icon component with inline SVG paths"
```

---

## Task 6: IconRail Redesign

**Files:**
- Modify: `src/components/IconRail.tsx`
- Modify: `src/styles.css` (icon-rail section, around line 2478-2563)

- [ ] **Step 1: Rewrite IconRail.tsx**

Replace the entire content of `src/components/IconRail.tsx`:

```tsx
/**
 * IconRail — thin vertical nav on the far left.
 *
 * SVG icons, animated active indicator pill, queue badge with pulse.
 */

import { useRef, useEffect, useState } from "react";
import Icon from "./Icon";

export type AppSection = "generate" | "models" | "gallery" | "settings";

interface Props {
  active: AppSection;
  onChange: (section: AppSection) => void;
  modelBrowserHasUpdate?: boolean;
  queueCount?: number;
  queueOpen?: boolean;
  onToggleQueue?: () => void;
}

interface NavItem {
  id: AppSection;
  icon: string;
  label: string;
  shortcut?: string;
}

const TOP_ITEMS: NavItem[] = [
  { id: "generate", icon: "sparkle", label: "Generate", shortcut: "⌘1" },
  { id: "models", icon: "cube", label: "Models", shortcut: "⌘M" },
  { id: "gallery", icon: "grid", label: "Gallery", shortcut: "⌘2" },
];

export default function IconRail({
  active,
  onChange,
  modelBrowserHasUpdate,
  queueCount,
  queueOpen,
  onToggleQueue,
}: Props) {
  const btnRefs = useRef<(HTMLButtonElement | null)[]>([]);
  const queueRef = useRef<HTMLButtonElement | null>(null);
  const [indicatorTop, setIndicatorTop] = useState(0);

  // Find the active index across top items + queue
  const activeTopIndex = TOP_ITEMS.findIndex((item) => item.id === active);

  useEffect(() => {
    if (queueOpen && queueRef.current) {
      setIndicatorTop(queueRef.current.offsetTop);
    } else if (activeTopIndex >= 0 && btnRefs.current[activeTopIndex]) {
      setIndicatorTop(btnRefs.current[activeTopIndex]!.offsetTop);
    }
  }, [activeTopIndex, queueOpen]);

  const showIndicator = activeTopIndex >= 0 || queueOpen;

  return (
    <nav className="icon-rail">
      {showIndicator && (
        <div
          className="icon-rail__indicator"
          style={{ transform: `translateY(${indicatorTop}px)` }}
        />
      )}

      <div className="icon-rail__top">
        {TOP_ITEMS.map((item, i) => (
          <button
            key={item.id}
            ref={(el) => { btnRefs.current[i] = el; }}
            className={`icon-rail__btn ${active === item.id && !queueOpen ? "icon-rail__btn--active" : ""}`}
            aria-current={active === item.id && !queueOpen ? "page" : undefined}
            onClick={() => onChange(item.id)}
            data-tooltip={`${item.label}${item.shortcut ? ` (${item.shortcut})` : ""}`}
          >
            <Icon name={item.icon} />
            <span className="icon-rail__label">{item.label}</span>
            {item.id === "models" && modelBrowserHasUpdate && (
              <span className="icon-rail__badge" />
            )}
          </button>
        ))}
      </div>

      <div className="icon-rail__bottom">
        <hr className="icon-rail__separator" />
        {onToggleQueue && (
          <button
            ref={queueRef}
            className={`icon-rail__btn ${queueOpen ? "icon-rail__btn--active" : ""}`}
            onClick={onToggleQueue}
            data-tooltip="Job Queue"
          >
            <Icon name="layers" />
            <span className="icon-rail__label">Queue</span>
            {(queueCount ?? 0) > 0 && (
              <span
                className={`icon-rail__badge icon-rail__badge--count ${
                  (queueCount ?? 0) > 0 ? "icon-rail__badge--active" : ""
                }`}
              >
                {queueCount}
              </span>
            )}
          </button>
        )}
      </div>
    </nav>
  );
}
```

- [ ] **Step 2: Update icon-rail CSS**

Replace the icon-rail CSS section (around line 2478-2563) with:

```css
/* ── Icon Rail ───────────────────────────────────────────────── */

.icon-rail {
  width: 56px;
  min-width: 56px;
  background: var(--bg-secondary);
  border-right: 1px solid var(--border-subtle);
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  padding: 8px 0;
  box-shadow: var(--shadow-sm);
  z-index: var(--z-rail);
  position: relative;
}

.icon-rail__indicator {
  position: absolute;
  left: 0;
  top: 0;
  width: 3px;
  height: 20px;
  border-radius: 0 3px 3px 0;
  background: var(--accent);
  transition: transform 0.2s ease-out;
}

@media (prefers-reduced-motion: reduce) {
  .icon-rail__indicator {
    transition: none;
  }
}

.icon-rail__top,
.icon-rail__bottom {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;
}

.icon-rail__btn {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 2px;
  width: 48px;
  height: 48px;
  border: none;
  background: transparent;
  border-radius: var(--radius-md);
  cursor: pointer;
  color: var(--text-muted);
  transition: color 0.15s, background 0.15s;
  position: relative;
}

.icon-rail__btn:hover {
  background: var(--bg-surface);
  color: var(--text-secondary);
  box-shadow: inset var(--shadow-sm);
}

.icon-rail__btn--active {
  background: var(--accent-subtle);
  color: var(--accent);
}

.icon-rail__btn--active:hover {
  background: var(--accent-subtle);
  color: var(--accent);
}

.icon-rail__label {
  font-size: var(--font-xs);
  font-weight: 500;
  letter-spacing: 0.02em;
  text-transform: uppercase;
}

.icon-rail__separator {
  width: 24px;
  border: none;
  border-top: 1px solid var(--border-subtle);
  margin: 4px auto;
}

.icon-rail__badge {
  position: absolute;
  top: 8px;
  right: 8px;
  width: 7px;
  height: 7px;
  border-radius: var(--radius-full);
  background: var(--accent);
}

.icon-rail__badge--count {
  width: auto;
  height: auto;
  padding: 0 4px;
  font-size: var(--font-xs);
  font-weight: 700;
  line-height: 14px;
  min-width: 14px;
  text-align: center;
  color: #fff;
}

.icon-rail__badge--active {
  animation: pulse-badge 2s ease-in-out infinite;
}

@keyframes pulse-badge {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.6; }
}

@media (prefers-reduced-motion: reduce) {
  .icon-rail__badge--active {
    animation: none;
  }
}

/* macOS traffic light clearance */
.app--macos .icon-rail {
  padding-top: 40px;
}
```

- [ ] **Step 3: Verify build**

Run: `npm run build`
Expected: Clean build. Icons should render as SVG line art. Active pill should slide between sections.

- [ ] **Step 4: Commit**

```bash
git add src/components/IconRail.tsx src/components/Icon.tsx src/styles.css
git commit -m "feat(icon-rail): SVG icons, animated indicator pill, separator, aria-current"
```

---

## Task 7: ModelDropdown Component

**Files:**
- Create: `src/components/ModelDropdown.tsx`

- [ ] **Step 1: Create ModelDropdown.tsx**

```tsx
/**
 * ModelDropdown — custom combobox replacing native <select>.
 *
 * ARIA: Select-Only Combobox pattern (APG).
 * Trigger is <div role="combobox">, panel is <div role="listbox">.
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
```

- [ ] **Step 2: Add ModelDropdown CSS**

Add to `src/styles.css` after the topbar section (after `.topbar__eject:hover`):

```css
/* ── Model Dropdown ──────────────────────────────────────────── */

.model-dropdown {
  position: relative;
  flex: 1;
  display: flex;
  justify-content: center;
}

.model-dropdown__trigger {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 14px;
  background: var(--bg-tertiary);
  border: 1px solid var(--border);
  border-radius: var(--radius-full);
  cursor: pointer;
  min-width: 200px;
  max-width: 360px;
  transition: border-color 0.15s;
}

.model-dropdown__trigger:hover {
  border-color: var(--accent);
}

.model-dropdown__trigger--open {
  border-color: var(--border-accent);
}

.model-dropdown__dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  flex-shrink: 0;
}

.model-dropdown__name {
  font-size: var(--font-base);
  font-weight: 600;
  color: var(--text-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  flex: 1;
}

.model-dropdown__placeholder {
  font-size: var(--font-base);
  color: var(--text-muted);
  flex: 1;
}

.model-dropdown__chevron {
  color: var(--text-muted);
  flex-shrink: 0;
  transition: transform 0.15s;
}

.model-dropdown__trigger--open .model-dropdown__chevron {
  transform: rotate(180deg);
}

.model-dropdown__panel {
  position: absolute;
  top: calc(100% + 4px);
  left: 50%;
  transform: translateX(-50%);
  min-width: 300px;
  max-width: 420px;
  max-height: min(400px, calc(100vh - 120px));
  overflow-y: auto;
  background: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-lg);
  z-index: var(--z-dropdown);
  padding: 4px;
  animation: dropdown-open 120ms ease-out;
}

@keyframes dropdown-open {
  from {
    opacity: 0;
    transform: translateX(-50%) translateY(-4px);
  }
  to {
    opacity: 1;
    transform: translateX(-50%) translateY(0);
  }
}

@media (prefers-reduced-motion: reduce) {
  .model-dropdown__panel {
    animation: none;
  }
}

.model-dropdown__option {
  padding: 8px 12px;
  border-radius: var(--radius-md);
  cursor: pointer;
  border-left: 2px solid transparent;
}

.model-dropdown__option:hover {
  background: var(--bg-surface-2);
}

.model-dropdown__option--highlighted {
  border-left-color: var(--border-accent);
}

.model-dropdown__option--selected {
  background: var(--accent-subtle);
}

.model-dropdown__option-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.model-dropdown__option-name {
  font-size: var(--font-base);
  font-weight: 500;
  color: var(--text-primary);
  flex: 1;
}

.model-dropdown__local-badge {
  font-size: var(--font-xs);
  color: var(--green);
  flex-shrink: 0;
}

.model-dropdown__option-meta {
  font-size: var(--font-xs);
  color: var(--text-muted);
  margin-left: 16px;
  margin-top: 2px;
}

.model-dropdown__browse-link {
  display: block;
  width: 100%;
  padding: 8px 12px;
  margin-top: 4px;
  border: none;
  border-top: 1px solid var(--border-subtle);
  background: none;
  color: var(--accent);
  font-size: var(--font-sm);
  cursor: pointer;
  text-align: center;
}

.model-dropdown__browse-link:hover {
  text-decoration: underline;
}

.model-dropdown__empty {
  padding: 16px;
  text-align: center;
  color: var(--text-muted);
  font-size: var(--font-sm);
}

.model-dropdown__browse-btn {
  margin-top: 8px;
  padding: 6px 16px;
  background: var(--accent);
  color: #fff;
  border: none;
  border-radius: var(--radius-md);
  font-size: var(--font-sm);
  cursor: pointer;
}

.model-dropdown__browse-btn:hover {
  background: var(--accent-hover);
}
```

- [ ] **Step 3: Verify build**

Run: `npm run build`
Expected: Clean build (ModelDropdown is created but not wired into TopBar yet).

- [ ] **Step 4: Commit**

```bash
git add src/components/ModelDropdown.tsx src/styles.css
git commit -m "feat: add ModelDropdown custom combobox component"
```

---

## Task 8: TopBar Redesign

**Files:**
- Modify: `src/components/TopBar.tsx`
- Modify: `src/styles.css` (topbar section, around line 181-303)

- [ ] **Step 1: Rewrite TopBar.tsx**

Replace the entire content:

```tsx
/**
 * TopBar — model-as-hero, always visible.
 *
 * Custom model dropdown (combobox), version badge, drag region.
 */

import { ModelInfo } from "../lib/api";
import ModelDropdown from "./ModelDropdown";

interface Props {
  models: ModelInfo[];
  selectedModel: ModelInfo | null;
  onSelectModel: (model: ModelInfo) => void;
  onEject: () => void;
  onGetModels: () => void;
  modelLoaded: boolean;
}

export default function TopBar({
  models,
  selectedModel,
  onSelectModel,
  onEject,
  onGetModels,
  modelLoaded,
}: Props) {
  return (
    <header className="topbar" data-tauri-drag-region>
      <div className="topbar__brand">
        <span className="topbar__logo">🐰</span>
        <span className="topbar__name">Flopsy</span>
        <span className="topbar__version">alpha</span>
      </div>

      <ModelDropdown
        models={models}
        selectedModel={selectedModel}
        onSelectModel={onSelectModel}
        onBrowseModels={onGetModels}
      />

      <div className="topbar__actions">
        {modelLoaded && (
          <button
            className="topbar__eject"
            onClick={onEject}
            data-tooltip="Unload model"
            aria-label="Unload model"
          >
            ⏏
          </button>
        )}
      </div>
    </header>
  );
}
```

- [ ] **Step 2: Update topbar CSS**

Replace the topbar CSS (around line 181-303). Remove the old `.topbar__select`, `.topbar__get-models`, `.topbar__model-meta`, `.topbar__model-id`, `.topbar__compat-dot` rules. Update `.topbar`:

```css
.topbar {
  display: flex;
  align-items: center;
  height: 52px;
  padding: 0 16px;
  background: var(--bg-secondary);
  border-bottom: 1px solid var(--border);
  gap: 16px;
  box-shadow: var(--shadow-down);
  z-index: var(--z-panel);
}

.topbar__brand {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.topbar__logo {
  font-size: var(--font-xl);
}

.topbar__name {
  font-weight: 700;
  font-size: var(--font-md);
  letter-spacing: -0.01em;
}

.topbar__version {
  font-size: var(--font-xs);
  background: var(--bg-tertiary);
  border-radius: var(--radius-full);
  padding: 1px 6px;
  color: var(--text-muted);
}

.topbar__actions {
  flex-shrink: 0;
}

.topbar__eject {
  background: var(--bg-tertiary);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  color: var(--text-secondary);
  padding: 4px 10px;
  font-size: var(--font-md);
  cursor: pointer;
  transition: all 0.15s;
}

.topbar__eject:hover {
  border-color: var(--red);
  color: var(--red);
  background: rgba(239, 68, 68, 0.08);
}

/* macOS traffic light clearance */
.app--macos .topbar {
  padding-left: 16px;
}
```

Remove the old `-webkit-app-region` rules from styles.css. Search for `-webkit-app-region: drag` and `-webkit-app-region: no-drag` and remove those lines (they were on `.topbar`, `.topbar__model-selector`, `.topbar__actions`). The `data-tauri-drag-region` attribute on the HTML element replaces them.

- [ ] **Step 3: Verify build**

Run: `npm run build`
Expected: Clean build. The topbar should show the custom dropdown pill instead of native select.

- [ ] **Step 4: Commit**

```bash
git add src/components/TopBar.tsx src/components/ModelDropdown.tsx src/styles.css
git commit -m "feat(topbar): custom model dropdown, version badge, data-tauri-drag-region"
```

---

## Task 9: Tauri Title Bar Overlay

**Files:**
- Modify: `src-tauri/Cargo.toml`
- Modify: `src-tauri/src/lib.rs`
- Modify: `src-tauri/tauri.conf.json`
- Modify: `src/App.tsx`

⚠️ This task changes window rendering fundamentally. Test manually after each step. Rollback: revert `tauri.conf.json` changes + remove macOS CSS padding.

- [ ] **Step 1: Install @tauri-apps/plugin-os**

Run:
```bash
npm install @tauri-apps/plugin-os
```

- [ ] **Step 2: Add Rust dependency**

In `src-tauri/Cargo.toml`, add to `[dependencies]`:
```toml
tauri-plugin-os = "2"
```

- [ ] **Step 3: Register plugin in lib.rs**

In `src-tauri/src/lib.rs`, add the OS plugin to the builder chain:

```rust
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .plugin(tauri_plugin_os::init())
        .invoke_handler(tauri::generate_handler![get_system_info])
        .run(tauri::generate_context!())
        .expect("error while running Flopsy");
}
```

- [ ] **Step 4: Update tauri.conf.json**

Add overlay title bar settings to the window config:

```json
{
  "windows": [
    {
      "title": "Flopsy",
      "width": 1200,
      "height": 800,
      "resizable": true,
      "minWidth": 900,
      "minHeight": 600,
      "titleBarStyle": "Overlay",
      "hiddenTitle": true,
      "trafficLightPosition": { "x": 12, "y": 16 }
    }
  ]
}
```

- [ ] **Step 5: Add macOS platform detection in App.tsx**

At the top of `src/App.tsx`, add the import:
```tsx
import { platform } from "@tauri-apps/plugin-os";
```

Inside the `App` component, add a `useEffect` before the existing effects:
```tsx
// Detect macOS for traffic light padding
useEffect(() => {
  platform().then((os) => {
    if (os === "macos") document.body.classList.add("app--macos");
  }).catch(() => {
    // Not running in Tauri (e.g., browser dev mode) — skip
  });
}, []);
```

- [ ] **Step 6: Test manually**

Run: `npm run tauri dev`
Expected:
- Native title bar is gone — the topbar IS the title bar
- macOS traffic lights (close/minimize/zoom) appear in the top-left of the icon rail area, above the first nav button
- Dragging the topbar moves the window
- Clicking the model dropdown does NOT drag the window

If traffic lights overlap buttons or drag doesn't work, rollback: remove `titleBarStyle`, `hiddenTitle`, `trafficLightPosition` from `tauri.conf.json`.

- [ ] **Step 7: Commit**

```bash
git add src-tauri/Cargo.toml src-tauri/src/lib.rs src-tauri/tauri.conf.json src/App.tsx package.json package-lock.json
git commit -m "feat(tauri): overlay title bar with traffic light positioning"
```

---

## Task 10: Backend — `available_backends` Field

**Files:**
- Modify: `backend/flopsy/hardware.py:33-50`
- Modify: `backend/flopsy/server.py:96-103`
- Modify: `src/lib/api.ts:9-24`

- [ ] **Step 1: Add detection function in hardware.py**

Add this function after the `SystemProfile` class (after line 50):

```python
def detect_available_backends() -> list[str]:
    """Detect which inference backends are importable on this system."""
    backends = []
    try:
        import mflux  # noqa: F401
        backends.append("mlx")
    except ImportError:
        pass
    try:
        import coremltools  # noqa: F401
        backends.append("coreml")
    except ImportError:
        pass
    try:
        import diffusers  # noqa: F401
        backends.append("diffusers")
    except ImportError:
        pass
    return backends
```

- [ ] **Step 2: Update HardwareResponse in server.py**

Add the field to the `HardwareResponse` Pydantic model (around line 96-103):

```python
class HardwareResponse(BaseModel):
    os: str
    arch: str
    ram_mb: int
    gpus: list[dict]
    recommended_accelerator: str
    has_gpu: bool
    best_vram_mb: int
    available_backends: list[str]
```

- [ ] **Step 3: Include `available_backends` in the hardware endpoint**

Update the `get_hardware` route (around line 135-154) to include the new field:

```python
from flopsy.hardware import detect_hardware, SystemProfile, detect_available_backends
```

In the `lifespan` function, after `hw_profile = detect_hardware()`, add:
```python
    available_backends = detect_available_backends()
```

Make `available_backends` a module-level variable (similar to `hw_profile`) so the route can access it.

In the `get_hardware` return, add:
```python
        available_backends=available_backends,
```

- [ ] **Step 4: Update TypeScript interface**

In `src/lib/api.ts`, add to the `HardwareProfile` interface (around line 23):

```typescript
export interface HardwareProfile {
  os: string;
  arch: string;
  ram_mb: number;
  gpus: GPUInfo[];
  recommended_accelerator: string;
  has_gpu: boolean;
  best_vram_mb: number;
  available_backends: string[];
}
```

- [ ] **Step 5: Verify backend starts**

Run: `cd backend && .venv/bin/flopsy-backend`
Then: `curl http://127.0.0.1:18423/api/hardware | python3 -m json.tool`
Expected: Response includes `"available_backends": ["mlx", "coreml", "diffusers"]` (or whichever are installed).

- [ ] **Step 6: Verify frontend build**

Run: `npm run build`
Expected: Clean build.

- [ ] **Step 7: Commit**

```bash
git add backend/flopsy/hardware.py backend/flopsy/server.py src/lib/api.ts
git commit -m "feat(backend): add available_backends to hardware profile"
```

---

## Task 11: HardwareFooter Redesign

**Files:**
- Modify: `src/components/HardwareFooter.tsx`
- Modify: `src/styles.css` (hw-footer section, around line 1171-1227)

- [ ] **Step 1: Rewrite HardwareFooter.tsx**

Replace the entire content:

```tsx
/**
 * HardwareFooter — always-visible bottom status bar.
 *
 * Left group: connection + GPU + accelerator.
 * Right group: memory + available backends.
 * Right group hidden at <1000px.
 */

import { HardwareProfile } from "../lib/api";
import { formatMB, acceleratorLabel, acceleratorColor } from "../lib/formatting";

interface Props {
  hardware: HardwareProfile | null;
  backendConnected: boolean;
}

function Separator() {
  return <span className="hw-footer__separator" aria-hidden="true">|</span>;
}

function backendDisplayName(backend: string): string {
  const names: Record<string, string> = {
    mlx: "MLX",
    coreml: "Core ML",
    diffusers: "Diffusers",
  };
  return names[backend] || backend;
}

export default function HardwareFooter({ hardware, backendConnected }: Props) {
  if (!backendConnected) {
    return (
      <footer className="hw-footer">
        <div className="hw-footer__group">
          <span className="hw-footer__dot hw-footer__dot--disconnected" />
          <span>Backend disconnected</span>
        </div>
      </footer>
    );
  }

  if (!hardware) {
    return (
      <footer className="hw-footer">
        <div className="hw-footer__group">
          <span className="hw-footer__dot hw-footer__dot--detecting" />
          <span>Detecting hardware...</span>
        </div>
      </footer>
    );
  }

  const acc = hardware.recommended_accelerator;
  const gpu = hardware.gpus[0];
  const isMPS = acc === "mps";

  return (
    <footer className="hw-footer">
      {/* Left group — always visible */}
      <div className="hw-footer__group">
        <span className="hw-footer__dot hw-footer__dot--connected" />
        <span>Connected</span>
        <Separator />
        <span className="hw-footer__dot" style={{ backgroundColor: acceleratorColor(acc) }} />
        <span>{gpu ? gpu.name : "CPU only"}</span>
        <Separator />
        <span>{acceleratorLabel(acc)}</span>
      </div>

      {/* Right group — hidden at <1000px */}
      <div className="hw-footer__group hw-footer__group--right">
        {isMPS ? (
          <span>Unified Memory {formatMB(hardware.ram_mb)}</span>
        ) : gpu ? (
          <>
            <span>VRAM {formatMB(gpu.vram_mb)}</span>
            <Separator />
            <span>RAM {formatMB(hardware.ram_mb)}</span>
          </>
        ) : (
          <span>RAM {formatMB(hardware.ram_mb)}</span>
        )}
        {hardware.available_backends && hardware.available_backends.length > 0 && (
          <>
            <Separator />
            <span>
              {hardware.available_backends
                .map(backendDisplayName)
                .join(" + ")}
            </span>
          </>
        )}
      </div>
    </footer>
  );
}
```

- [ ] **Step 2: Update hw-footer CSS**

Replace the hw-footer CSS section (around line 1171-1227):

```css
.hw-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  height: 28px;
  padding: 0 12px;
  background: var(--bg-secondary);
  border-top: 1px solid var(--border);
  font-size: var(--font-xs);
  color: var(--text-muted);
  flex-shrink: 0;
  box-shadow: var(--shadow-up);
  z-index: var(--z-rail);
}

.hw-footer__group {
  display: flex;
  align-items: center;
  gap: 6px;
}

.hw-footer__group--right {
  margin-left: auto;
}

@media (max-width: 999px) {
  .hw-footer__group--right {
    display: none;
  }
}

.hw-footer__dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  flex-shrink: 0;
}

.hw-footer__dot--connected {
  background: var(--green);
}

.hw-footer__dot--disconnected {
  background: var(--red);
}

.hw-footer__dot--detecting {
  background: var(--yellow);
  animation: pulse 1.5s ease-in-out infinite;
}

@keyframes pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.4; }
}

.hw-footer__separator {
  color: var(--border);
  margin: 0 2px;
  user-select: none;
}
```

Remove the old `.hw-footer__item`, `.hw-footer__label` rules — they're no longer used.

- [ ] **Step 3: Verify build**

Run: `npm run build`
Expected: Clean build. Footer shows two groups with separators.

- [ ] **Step 4: Commit**

```bash
git add src/components/HardwareFooter.tsx src/styles.css
git commit -m "feat(footer): two-group layout, unified memory, dynamic backends"
```

---

## Task 12: Final Cleanup

**Files:**
- Modify: `src/styles.css` (`:root` block)

- [ ] **Step 1: Remove deprecated tokens from `:root`**

Remove these lines from `:root` if they still exist:
- `--bg-hover: #252532;`
- `--bg-input: #1a1a24;`
- `--radius: 8px;` (now `--radius-md`)

- [ ] **Step 2: Verify no raw values remain**

Run these checks:
```bash
# No raw font-size (except decorative)
grep -n 'font-size:' src/styles.css | grep -v 'var(--font-' | grep -v '1.8rem\|2.2rem\|2.4rem\|3rem\|4rem'

# No raw z-index (except auto)
grep -n 'z-index:' src/styles.css | grep -v 'var(--z-' | grep -v 'auto'

# No --bg-hover or --bg-input references
grep -n 'bg-hover\|bg-input' src/styles.css

# No bare --radius (without suffix)
grep -n 'var(--radius)' src/styles.css

# No bare --surface-2 (without --bg- prefix)
grep -n 'var(--surface-2' src/styles.css

# No -webkit-app-region
grep -n 'webkit-app-region' src/styles.css
```

Expected: All empty (no matches).

- [ ] **Step 3: Verify full build**

Run: `npm run build`
Expected: Clean build, no TypeScript errors, no unused imports.

- [ ] **Step 4: Commit**

```bash
git add src/styles.css
git commit -m "chore: remove deprecated tokens and verify clean migration"
```

---

## Verification

After all tasks, run through the spec's testing checklist (`docs/superpowers/specs/2026-04-05-shell-redesign.md`, Testing Checklist section). Key items to manually verify:

1. SVG icons render consistently in the icon rail
2. Model dropdown opens/closes correctly (click, Escape, click-outside)
3. Keyboard navigation works (ArrowDown/Up, Home/End, Enter, Escape)
4. Active pill animates between sections
5. macOS traffic lights are visible and don't overlap content
6. Window dragging works via topbar
7. Footer shows correct memory format (Unified on MPS, VRAM+RAM on CUDA)
8. Footer right group hides at narrow widths
9. All `prefers-reduced-motion` animations are disabled
10. Focus indicators (double-ring) visible on all interactive elements
