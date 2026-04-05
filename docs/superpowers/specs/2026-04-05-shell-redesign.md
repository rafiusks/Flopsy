# UI Redesign: App Shell

**Date:** 2026-04-05
**Scope:** IconRail, TopBar, HardwareFooter, App layout CSS, design tokens, backend `available_backends` field
**Goal:** Elevate the outer chrome from "functional dark theme" to "polished desktop app" — the frame that every section (Generate, Gallery, Models) sits inside.

---

## Current State

```
┌───┬──────────────────────────────────────────┐
│   │  TopBar: 🐰 Flopsy [ Model ▾ ] ⏏        │
│ I ├────────────┬─────────────────────────────┤
│ c │  Settings  │                             │
│ o │  Panel     │      Canvas / Section       │
│ n │  (left)    │                             │
│   │            ├─────────────────────────────┤
│ R │            │  Prompt bar                 │
│ a ├────────────┴─────────────────────────────┤
│ i │  HardwareFooter                          │
│ l │                                          │
└───┴──────────────────────────────────────────┘
```

**What works:** The three-column layout (icon rail + settings + canvas) is sound. The dark theme is appropriate. Keyboard shortcuts exist for all primary nav. The hardware footer is genuinely useful.

**What doesn't:**

- **Emoji icons** — The IconRail uses Unicode characters (✦ ⬡ ▦ ☰) that render inconsistently across platforms and look amateur at any zoom level. Every polished app in this category (LM Studio, Draw Things, Brainwave) uses SVG or icon-font glyphs.
- **Native `<select>` for model picker** — The TopBar's model selector is a raw `<select>` element. It inherits the OS dropdown style, breaks the dark theme, and can't show metadata (compatibility dot, download status, model size).
- **Flat depth hierarchy** — The icon rail, settings panel, canvas, and top bar all use nearly identical background colors (`--bg-secondary` vs `--bg-tertiary` — only 8 hex values apart: `#16161d` vs `#1e1e28`). Panels don't feel like distinct surfaces.
- **30 distinct font sizes** — The CSS uses 30 different `font-size` values (from `0.58rem` to `4rem`). There's no type scale. Adjacent elements often differ by `0.03rem` (e.g., `0.78rem` vs `0.75rem` vs `0.72rem`) — visually indistinguishable but creates maintenance overhead.
- **No surface elevation** — No box-shadow, no subtle gradients, no glassmorphism anywhere. Every panel boundary is a 1px solid border. The UI feels like a single flat plane.
- **Footer underutilized** — Shows only connection status and GPU name. The original `HardwareBar` component (since removed) showed VRAM, RAM, and accelerator type — useful info for an image gen app.
- **`--surface-2` used but undefined** — Six CSS selectors reference `var(--surface-2)` (some with fallback values like `var(--surface-2, #333)`) which isn't in `:root`. Falls back to transparent or the inline fallback. This spec renames all six to `--bg-surface-2` for naming consistency.

---

## Design Tokens

### Type Scale

Collapse 30 font sizes to 6 named tokens. Map every element in the app to one of these.

```css
:root {
  --font-xs:   0.7rem;   /* 11.2px — badges, tiny labels (above browser minimums) */
  --font-sm:   0.75rem;  /* 12px   — metadata, captions, tag chips */
  --font-base: 0.85rem;  /* 13.6px — body text, button labels, inputs */
  --font-md:   0.95rem;  /* 15.2px — section titles, prominent labels */
  --font-lg:   1.15rem;  /* 18.4px — page headings, model name */
  --font-xl:   1.5rem;   /* 24px   — hero text, onboarding headings */
}
```

**Note on `--font-xs`:** The original value of `0.68rem` (10.9px) is below the minimum readable font size enforced by some browsers (Chrome enforces 10px; some CJK locales enforce 12px). Bumped to `0.7rem` (11.2px) which remains visually tiny but avoids rendering inconsistencies. For elements that were previously `0.58rem`–`0.6rem` (badge counts, icon rail labels), `0.7rem` is a slight increase that improves readability without changing the visual role. In CJK locales where the minimum is 12px, `--font-xs` elements (badges, queue counts, icon labels) will render at 12px instead of 11.2px — this is acceptable since these elements contain numbers or short Latin strings, not CJK characters, and 12px is still visually small.

**Migration rule:** Round every existing `font-size` to the nearest token. If two adjacent elements used `0.78rem` and `0.75rem`, they both become `--font-sm`. If an element was `0.85rem` or `0.8rem`, it becomes `--font-base`.

**px-based font sizes:** The CSS also contains 14 occurrences using `px` instead of `rem` (10px, 11px, 12px, 13px). Map these to tokens too: `10px`/`11px` → `--font-xs`, `12px` → `--font-sm`, `13px` → `--font-base`.

### Surface Elevation

Add shadow tokens and redefine background layers with more contrast between them.

```css
:root {
  /* Backgrounds — increase separation between layers */
  --bg-primary:   #0c0c10;  /* deepest: app body, canvas bg */
  --bg-secondary: #131318;  /* panels: settings, gallery */
  --bg-tertiary:  #1c1c26;  /* cards, inputs, interactive surfaces */
  --bg-surface:   #24243a;  /* elevated: dropdowns, popovers, toasts */
  --bg-surface-2: #2e2e42;  /* highest: hover states on elevated surfaces */

  /* Elevation shadows */
  --shadow-sm: 0 1px 2px rgba(0, 0, 0, 0.3);
  --shadow-md: 0 4px 12px rgba(0, 0, 0, 0.4);
  --shadow-lg: 0 8px 24px rgba(0, 0, 0, 0.5);

  /* Directional variants for top/bottom edges (footer, topbar) */
  --shadow-up:   0 -1px 2px rgba(0, 0, 0, 0.3);
  --shadow-down: 0 1px 2px rgba(0, 0, 0, 0.3);
}
```

**Key change:** `--bg-primary` goes darker (`#0c0c10` vs current `#0f0f13`) and `--bg-surface` goes lighter (`#24243a` vs current `#1e1e2e`). This widens the luminance gap between the deepest and highest layers from ~10 to ~18 on the L* scale.

**Legacy token migration:** The current `:root` defines `--bg-hover: #252532` (8 uses) and `--bg-input: #1a1a24`. These are absorbed into the new scale:
- `--bg-hover` → `--bg-surface` (#24243a). The old value (#252532) is close enough; using the new token ensures consistency with the elevation system.
- `--bg-input` → `--bg-tertiary` (#1c1c26). Input backgrounds should sit at the card/interactive surface level, one step above panels.
Remove `--bg-hover` and `--bg-input` from `:root` after migration.

### Z-Index Scale

Centralize all z-index values as CSS custom properties to prevent conflicts and make the layering strategy greppable:

```css
:root {
  --z-canvas:   0;   /* content well — deepest */
  --z-panel:    1;   /* settings panel, top bar */
  --z-rail:     2;   /* icon rail, footer */
  --z-dropdown: 50;  /* model dropdown, popovers */
  --z-queue:    30;  /* queue panel overlay */
  --z-overlay:  100; /* lightbox, modals */
}
```

All component CSS should reference these tokens instead of raw numbers. This single source of truth prevents the common pattern where a new component picks an arbitrary z-index that conflicts with an existing one.

### Focus Indicators

Every interactive element (buttons, dropdown trigger, dropdown options, eject button) needs a visible `:focus-visible` style. The default browser focus ring (blue outline) has poor contrast on dark backgrounds. Define a consistent focus indicator:

```css
:root {
  --focus-ring: 0 0 0 2px var(--bg-primary), 0 0 0 4px var(--accent);
}

/* Apply to all interactive elements */
.icon-rail__btn:focus-visible,
.topbar__eject:focus-visible,
.model-dropdown__trigger:focus-visible,
.model-dropdown__option:focus-visible {
  outline: none;
  box-shadow: var(--focus-ring);
}
```

The double-ring technique (dark inner ring from `--bg-primary`, colored outer ring from `--accent`) ensures 3:1 contrast against any component background, meeting WCAG 2.4.7 (Level A) and 2.4.11 (Level AA Focus Appearance). The inner ring creates separation between the component and the focus color, so it works regardless of the element's background.

### Border & Radius Refinement

```css
:root {
  --border:        #2a2a3a;  /* unchanged — primary borders */
  --border-subtle: #1e1e2c;  /* softer — panel internal dividers */
  --border-accent: rgba(139, 92, 246, 0.25);  /* new — accent-tinted for active states */

  /* Border radii */
  --radius-sm:  4px;   /* buttons, badges, small pills */
  --radius-md:  8px;   /* cards, inputs, dropdown items */
  --radius-lg:  12px;  /* dropdown panels, modals, large overlays */
  --radius-full: 99px; /* fully rounded pills (version badge, compat dot) */
}
```

**`--border-accent` usage:** Applied as `border-left: 2px solid var(--border-accent)` on the keyboard-highlighted dropdown option, and as `border-color: var(--border-accent)` on focus/active states of the model dropdown trigger.

**Radius token migration:** The current `:root` defines `--radius: 8px` (used 19 times) and `--radius-sm: 6px`. Rename `--radius` → `--radius-md` across all 19 references. The 77 raw `border-radius` values in the CSS should also be migrated to the nearest token during the type-scale migration pass (same mechanical find-and-replace approach): values ≤5px → `--radius-sm`, 6–10px → `--radius-md`, 11–14px → `--radius-lg`, ≥50px → `--radius-full`. Keep raw values for one-off decorative shapes (e.g., `50%` for circles).

---

## Component: IconRail

**File:** `src/components/IconRail.tsx` + CSS

### Current Problems
- Emoji icons (✦ ⬡ ▦ ☰) render differently on macOS, Windows, Linux
- 56px wide with stacked icon+label feels cramped
- No visual indicator for the active section beyond a color change (no shape)
- Queue badge uses same emoji approach

### Redesign

**Width:** Keep 56px — it's the right size for icon + micro-label.

**Icons:** Replace all emoji characters with inline SVGs. Use a single consistent style — 20×20px, 1.5px stroke, no fill (line icons). No external dependency needed.

```
Generate → sparkle/wand icon (4-point star)
Models   → cube/box icon (hexagonal box)
Gallery  → grid icon (2×2 grid)
Queue    → layers/stack icon (stacked horizontal lines)
```

Create a small `<Icon>` component (`src/components/Icon.tsx`) that maps icon names to SVG path data:
```tsx
// Each icon is an array of path strings to support multi-path icons
const PATHS: Record<string, string[]> = {
  sparkle: ["M12 2L14.5 9.5L22 12L14.5 14.5L12 22L9.5 14.5L2 12L9.5 9.5Z"],
  cube: ["M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z", "M3.27 6.96L12 12.01l8.73-5.05", "M12 22.08V12"],
  grid: ["M3 3h7v7H3z", "M14 3h7v7h-7z", "M3 14h7v7H3z", "M14 14h7v7h-7z"],
  layers: ["M12 2L2 7l10 5 10-5-10-5z", "M2 17l10 5 10-5", "M2 12l10 5 10-5"],
};

interface IconProps {
  name: string;
  size?: number;
  className?: string;
  /** Set to false for standalone icons that convey meaning without a text label */
  decorative?: boolean;
}

export default function Icon({ name, size = 20, className, decorative = true }: IconProps) {
  const paths = PATHS[name] ?? [];
  return (
    <svg width={size} height={size} viewBox="0 0 24 24"
      className={className}
      fill="none" stroke="currentColor" strokeWidth={1.5}
      strokeLinecap="round" strokeLinejoin="round"
      aria-hidden={decorative ? "true" : undefined}
      role={decorative ? undefined : "img"}>
      {paths.map((d, i) => <path key={i} d={d} />)}
    </svg>
  );
}
```
This keeps SVG noise out of the IconRail JSX, makes icons reusable across the app (TopBar chevron, footer icons, etc.), and is easy to add new icons to.

**Active indicator:** Add a 3px-wide rounded pill on the left edge of the active button, using `--accent`. This is the LM Studio / VS Code pattern — it creates a strong visual anchor without needing a background fill.

```css
.icon-rail__btn--active::before {
  content: "";
  position: absolute;
  left: 0;
  top: 50%;
  transform: translateY(-50%);
  width: 3px;
  height: 20px;
  border-radius: 0 3px 3px 0;
  background: var(--accent);
}
```

Keep the existing `--accent-subtle` background fill on active — the pill + background together create a clear "you are here" signal.

**Accessibility:** The active button must include `aria-current="page"` so screen readers announce which section is active:
```jsx
<button
  aria-current={active === item.id ? "page" : undefined}
  className={`icon-rail__btn ${active === item.id ? "icon-rail__btn--active" : ""}`}
  ...
>
```

**Transition:** The active pill position should animate smoothly when switching sections. Use a CSS transition on the `::before` pseudo-element. Since pseudo-elements can't easily animate between different buttons, an alternative approach is a single absolute-positioned `<div className="icon-rail__indicator">` that translates vertically based on the active index:
```css
.icon-rail__indicator {
  position: absolute;
  left: 0;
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
```
Position the indicator dynamically by reading the active button's `offsetTop` from a ref, rather than multiplying by a magic number. This avoids breakage if button heights change or the separator shifts positions:
```tsx
const btnRefs = useRef<(HTMLButtonElement | null)[]>([]);
const activeTop = btnRefs.current[activeIndex]?.offsetTop ?? 0;
// ...
<div className="icon-rail__indicator" style={{ transform: `translateY(${activeTop}px)` }} />
```
This creates a smooth sliding animation between sections that adapts to actual DOM layout.

**Hover:** Add `var(--shadow-sm)` inset on hover for a subtle pressed feel.

**Separator:** Add a thin `<hr>` between the top nav group and the bottom queue button, styled as:
```css
.icon-rail__separator {
  width: 24px;
  border: none;
  border-top: 1px solid var(--border-subtle);
  margin: 4px auto;
}
```

**Queue badge:** Replace the raw number with a styled pill. When jobs are active, pulse the badge gently:
```css
.icon-rail__badge--active {
  animation: pulse-badge 2s ease-in-out infinite;
}
@keyframes pulse-badge {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.6; }
}

/* WCAG 2.3.3: respect reduced-motion preference */
@media (prefers-reduced-motion: reduce) {
  .icon-rail__badge--active {
    animation: none;
  }
}
```

### Wireframe (text)

```
┌──────┐
│  ✦*  │  * = SVG sparkle icon
│ GEN  │
├──────┤
│  ◻   │
│ MOD  │
├──────┤
│  ⊞   │
│ GAL  │
├──────┤
│ ───  │  ← separator
├──────┤
│  ☰   │
│QUEUE │
│  •2  │  ← badge when jobs active
└──────┘
```

Active state shows purple pill on left edge + purple-tinted background.

---

## Component: TopBar

**File:** `src/components/TopBar.tsx` + CSS

### Current Problems
- Native `<select>` element breaks the dark theme on all platforms
- The model compatibility dot is tiny and easy to miss
- "Get Models →" link looks like an afterthought
- Brand + model selector + eject are the only three elements; the bar feels sparse
- `--webkit-app-region: drag` on the entire bar means the model selector needs `no-drag` — this is correct, keep it

### Redesign

**Height:** 52px. The Tauri title bar drag region needs enough height to grab comfortably, especially on macOS.

**Window controls (macOS):** Tauri 2 supports `titleBarStyle: "Overlay"` which keeps the native traffic lights (close/minimize/zoom) visible while allowing custom chrome underneath.

**⚠️ Critical layout note:** With `titleBarStyle: "Overlay"`, the traffic lights render at approximately `(12, 18)` through `(68, 18)` — which is the **top-left corner of the IconRail** (56px wide), NOT the TopBar. The traffic lights will overlap the first IconRail nav button. The fix has two parts:

1. **IconRail `padding-top`** — The IconRail must add ~40px of top padding on macOS to push the first nav button below the traffic lights:
   ```css
   /* macOS only — applied via body class or Tauri platform check */
   .app--macos .icon-rail {
     padding-top: 40px; /* clear traffic lights in overlay mode */
   }
   ```

2. **TopBar left padding** — The TopBar starts to the right of the IconRail (at x=56), so it partially overlaps the traffic light zone. Add modest left padding to ensure the brand doesn't crowd the edge:
   ```css
   .app--macos .topbar {
     padding-left: 16px; /* small buffer since IconRail handles the main traffic light clearance */
   }
   ```

On Windows/Linux (where there are no overlay traffic lights), neither padding is needed. Use a Tauri API check or a CSS class on `<body>` set at startup:

**Prerequisite:** `@tauri-apps/plugin-os` is not currently installed. Add it:
```bash
npm install @tauri-apps/plugin-os
cargo add tauri-plugin-os --manifest-path src-tauri/Cargo.toml
```
Then register in `src-tauri/src/lib.rs`: `.plugin(tauri_plugin_os::init())`.

```ts
// In App.tsx, on mount:
import { platform } from "@tauri-apps/plugin-os";
const os = await platform();
if (os === "macos") document.body.classList.add("app--macos");
```

**Tauri-native approach (preferred):** Tauri 2 supports `trafficLightPosition` in `tauri.conf.json` and a programmatic `set_traffic_lights_inset(x, y)` API for precise control over traffic light placement. Set in `tauri.conf.json`:
```json
{
  "windows": [{
    "titleBarStyle": "Overlay",
    "hiddenTitle": true,
    "trafficLightPosition": { "x": 12, "y": 16 }
  }]
}
```
The CSS padding on the IconRail and TopBar is still needed to prevent content from rendering behind the traffic lights — `trafficLightPosition` controls where macOS draws the buttons, not the web content inset.

**⚠️ Risk: Tauri config change.** The current `tauri.conf.json` has no `titleBarStyle` or `hiddenTitle`. Adding `titleBarStyle: "Overlay"` fundamentally changes window rendering — the native title bar disappears and traffic lights overlay the web content. This should be implemented as its own isolated step with manual verification. **Rollback:** remove `titleBarStyle` and `hiddenTitle` from `tauri.conf.json` and revert the CSS padding — the app returns to standard title bar immediately.

**Drag region:** Use `data-tauri-drag-region` attribute (Tauri 2 recommended) instead of `-webkit-app-region: drag`. The attribute is **non-inherited** — only elements that have it explicitly will act as drag targets. Clicks on children without the attribute (model selector, buttons) are handled normally as interactive events. This is a key advantage over `-webkit-app-region: drag`, which applies to the whole area and requires `no-drag` overrides on interactive children. Note: do NOT also set `-webkit-app-region: drag` alongside the Tauri attribute — on Windows this can cause right-click to always show the system context menu.

**Brand:** Keep 🐰 + "Flopsy" on the left. Add a subtle `--text-muted` version number or "alpha" badge:
```jsx
<span className="topbar__version">alpha</span>
```
Styled as a tiny pill: `font-size: var(--font-xs); background: var(--bg-tertiary); border-radius: 99px; padding: 1px 6px; color: var(--text-muted);`

**Model selector — custom dropdown:**

Replace the native `<select>` with a custom button + dropdown panel.

The **trigger button** looks like a pill (the current select shape is right):
```
[ ● DreamShaper 8              ▾ ]
```
Where `●` is the compatibility dot (colored), the model name is `--font-base` weight 600, and `▾` is a chevron-down SVG.

The **dropdown panel** opens below the button, anchored center. It's a `position: absolute` panel with `--bg-surface` background, `--shadow-lg` shadow, `--border` border, `border-radius: var(--radius-lg)`.

Each model option in the dropdown shows:
```
┌─────────────────────────────────────┐
│  ● DreamShaper 8             ✓ Local│
│    Stable Diffusion 1.5 · 1.8 GB   │
├─────────────────────────────────────┤
│  ● Juggernaut XL                    │
│    SDXL · 6.5 GB                    │
├─────────────────────────────────────┤
│  ● FLUX.1 Schnell            ✓ Local│
│    FLUX · 22.5 GB                   │
└─────────────────────────────────────┘
      [ Browse all models → ]
```

- Compatibility dot color-coded (green/yellow/orange/red)
- "Local" badge for downloaded models (green text)
- Architecture + size as secondary info
- Bottom link to model browser (replaces "Get Models →")
- **Empty state:** When no models are downloaded, show a friendly message instead of an empty list: "No models yet" with a prominent "Browse models →" button. This prevents a blank dropdown that offers no guidance.
- **Hover state:** Each option gets `background: var(--bg-surface-2)` on mouse hover. The keyboard-highlighted option uses a left-edge accent bar (2px `--accent` border-left) to distinguish keyboard focus from mouse hover. Both states are visually distinct so mouse and keyboard users each have clear feedback.
- Keyboard navigable: arrow keys move selection, Enter confirms, Escape closes
- Close on click-outside

**Implementation approach:** New `<ModelDropdown>` sub-component with controlled open/close state.

*ARIA pattern:*
- Trigger: `<div role="combobox" tabindex="0">` (not a `<button>` — combobox role requires a non-button element per APG Select-Only Combobox pattern), `aria-haspopup="listbox"`, `aria-expanded={isOpen}`, `aria-controls="model-listbox"`, `aria-activedescendant={highlightedId}`
- Dropdown panel: `role="listbox"`, `id="model-listbox"`
- Each option: `role="option"`, `aria-selected={isSelected}`, unique `id` for `aria-activedescendant` tracking

**Known issue:** `aria-activedescendant` has incomplete support in VoiceOver on Safari/macOS (WebKit bug). VoiceOver may not announce the highlighted option as it changes. Test with VoiceOver + Safari, VoiceOver + Chrome, and NVDA + Firefox before shipping. If VoiceOver support is inadequate, fall back to moving actual DOM focus between options with `roving tabindex` — this is more verbose but has universal AT support.

*Keyboard navigation:*
- `ArrowDown` / `ArrowUp` — move highlight between options
- `Home` / `End` — jump to first / last option
- `Enter` — select highlighted option, close, and return focus to trigger button
- `Escape` — close without changing selection, return focus to trigger button
- `Tab` — close and move focus to next element (natural tab order)
- When closed, `ArrowDown` or `Enter` or `Space` opens the dropdown

**Focus restoration:** On close (any method — Escape, Enter-select, click-outside, Tab), focus must return to the trigger button. Store a ref to the trigger and call `triggerRef.current?.focus()` in the close handler. This is critical for keyboard users who would otherwise lose their place in the page.

*Positioning and layering:*
- `position: absolute; top: calc(100% + 4px); left: 50%; transform: translateX(-50%)`
- `z-index: var(--z-dropdown)` (above QueuePanel at `--z-queue`, below lightbox overlay at `--z-overlay`)
- `max-height: min(400px, calc(100vh - 120px))` with `overflow-y: auto` for long model lists
- Close on click-outside via a `useEffect` with `document.addEventListener("mousedown", ...)` that checks `ref.contains(e.target)`. **Important:** add the listener on the next animation frame or microtask after opening to prevent a race condition where the trigger button's click event also fires the mousedown listener, causing the dropdown to open and immediately close:
  ```ts
  useEffect(() => {
    if (!isOpen) return;
    let handler: ((e: MouseEvent) => void) | null = null;
    const id = requestAnimationFrame(() => {
      handler = (e: MouseEvent) => {
        if (!ref.current?.contains(e.target as Node)) setIsOpen(false);
      };
      document.addEventListener("mousedown", handler);
    });
    return () => {
      cancelAnimationFrame(id);
      if (handler) document.removeEventListener("mousedown", handler);
    };
  }, [isOpen]);
  ```
  Note: the cleanup function is on the outer `useEffect` return, not inside the `requestAnimationFrame` callback — React only calls the function returned from the effect itself.

*Animation:*
- Open: `opacity 0→1` + `translateY(-4px)→0` over 120ms ease-out
- Close: fast fade-out (`opacity 1→0` over 60ms ease-in) — abrupt disappearance feels jarring; a very short fade prevents visual "pop" while still feeling instant.
- `prefers-reduced-motion`: when active, skip all transition/animation and show/hide instantly. The dropdown's `translateY` and opacity animations are non-essential motion.

**Eject button:** Keep the ⏏ icon but add a label on hover via CSS tooltip (not `title` attribute — those are slow and unstyled). When model is not loaded, hide the button entirely (current behavior is correct). Implementation: use a `data-tooltip="Unload model"` attribute and a `::after` pseudo-element:
```css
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
}
[data-tooltip]:hover::after {
  opacity: 1;
}
@media (prefers-reduced-motion: reduce) {
  [data-tooltip]::after { transition: none; }
}
```
This pattern is reusable across the app (icon rail buttons, toolbar buttons, etc.).

**Right side:** Keep minimal — just the eject button and potentially a connection status dot. Avoid duplicating hardware info from the footer into the top bar; two places showing the same data creates clutter rather than balance. The footer is the single source of truth for hardware status.

---

## Component: HardwareFooter

**File:** `src/components/HardwareFooter.tsx` + CSS

### Current Problems
- Shows only connection dot + GPU name — wastes the full-width bar
- The old `HardwareBar` component (since removed) was more informative
- No visual distinction between the footer and the settings panel border above it

### Redesign

**Height:** 28px. The footer is purely informational — no interactive/clickable elements. This avoids minimum touch-target requirements (44×44px per WCAG 2.5.8). If interactive elements are ever added to the footer (e.g., clickable backend names), bump to at least 32px and ensure each target meets minimum size.

**Background:** Use `--bg-secondary` with a `border-top: 1px solid var(--border)` — same as current, but add a very subtle top shadow to create lift:
```css
.hw-footer {
  box-shadow: var(--shadow-up);
}
```

**Content — two groups, left and right:**

Left group (connection + hardware):
```
● Connected  |  Apple M2 Pro  |  Metal
```

Right group (memory + backends):
```
Unified Memory 18.0 GB  |  MLX + Core ML + Diffusers
```

**Apple Silicon memory note:** On Apple Silicon, VRAM and RAM are the same unified memory pool. Showing "VRAM 18 GB | RAM 32 GB" would be misleading — it implies two separate pools. Instead show "Unified Memory {total} GB". On NVIDIA (CUDA) systems where VRAM and system RAM are separate, show both: "VRAM {x} GB | RAM {y} GB". The `hardware.gpus[0]` data already includes this — check `hardware.recommended_accelerator` to determine which format to use.

The "backends" indicator (e.g., "MLX + Core ML + Diffusers") shows which inference backends are **actually available** on this system — not a static string. The backend should expose an endpoint or include this in the hardware profile response (e.g., `available_backends: ["mlx", "coreml", "diffusers"]`). The footer renders only the backends present. On a typical Apple Silicon Mac with all dependencies installed, this shows "MLX + Core ML + Diffusers". On a system missing coremltools, it shows "MLX + Diffusers". On NVIDIA/Linux with only PyTorch, it shows "Diffusers".

**Backend change required:** Add `available_backends: list[str]` to the `HardwareProfile` Pydantic model in `backend/flopsy/hardware.py`. Detect at startup by checking import availability (`mflux` → "mlx", `coremltools` → "coreml", `diffusers` → "diffusers"). Also add the field to the `HardwareProfile` TypeScript interface in `src/lib/api.ts`.

All text at `--font-xs`. Separators are `|` characters in `--text-muted` wrapped in `<span aria-hidden="true">|</span>` — screen readers would otherwise read these as "vertical bar" or "pipe", which is noise. The `aria-hidden` keeps the DOM simple (no border divs) while hiding decorative characters from assistive tech.

**Responsive:** If window is narrow (<1000px), hide the right group. Left group is always visible. (Note: Tauri `minWidth` is 900px, so a breakpoint at <900px would never trigger.)

---

## App Layout CSS

**File:** `src/styles.css` — APP LAYOUT section

### Changes

**Panel borders → shadows for depth:**

The settings panel currently uses `border-right: 1px solid var(--border)`. Keep the border but add a subtle shadow on the right edge:
```css
.settings-panel {
  border-right: 1px solid var(--border);
  box-shadow: var(--shadow-md);
  z-index: var(--z-panel); /* above canvas so shadow renders */
}
```

This creates the perception that the settings panel floats slightly above the canvas — the same depth cue both reference apps use.

**Canvas area gets darkest background:**

The canvas / section area should use `--bg-primary` (darkest). This makes images pop against the background and creates a natural "recessed" feel — the content well is the deepest layer, panels float above it.

```css
.app__main {
  background: var(--bg-primary);
}

.app__section {
  background: var(--bg-primary);
}
```

**Icon rail gets its own depth level:**

```css
.icon-rail {
  background: var(--bg-secondary);
  border-right: 1px solid var(--border-subtle);
  box-shadow: var(--shadow-sm);
  z-index: var(--z-rail); /* above settings panel */
}
```

**Visual hierarchy summary:**

| Layer | Background | z-index | Shadow |
|-------|-----------|---------|--------|
| Canvas / content well | `--bg-primary` (#0c0c10) | `--z-canvas` (0) | none (deepest) |
| Settings panel | `--bg-secondary` (#131318) | `--z-panel` (1) | right edge |
| TopBar | `--bg-secondary` (#131318) | `--z-panel` (1) | bottom edge |
| IconRail | `--bg-secondary` (#131318) | `--z-rail` (2) | right edge |
| Footer | `--bg-secondary` (#131318) | `--z-rail` (2) | top edge |
| Queue panel | `--bg-secondary` (#131318) | `--z-queue` (30) | `--shadow-lg` |
| Dropdowns/overlays | `--bg-surface` (#24243a) | `--z-dropdown` (50) | `--shadow-lg` |
| Lightbox/modals | `--bg-primary` + overlay | `--z-overlay` (100) | `--shadow-lg` |

**Token naming note:** All background tokens use the `--bg-` prefix for consistency and grep-ability: `--bg-primary`, `--bg-secondary`, `--bg-tertiary`, `--bg-surface`, `--bg-surface-2`. The existing codebase uses `--surface-2` (without prefix) — rename these references during implementation.

---

## Type Scale Migration

This is the most tedious part but has the biggest payoff for visual cohesion. The mapping:

| Current values | Token | Usage |
|---|---|---|
| 0.58rem, 0.6rem, 0.65rem, 0.68rem | `--font-xs` | Badges, icon rail labels, footer metadata |
| 0.7rem, 0.72rem, 0.75rem, 0.78rem | `--font-sm` | Metadata tags, card captions, tooltips, tag chips |
| 0.8rem, 0.82rem, 0.85rem, 0.88rem | `--font-base` | Body text, buttons, inputs, descriptions |
| 0.9rem, 0.95rem, 1rem | `--font-md` | Section titles, model name in settings, prompts |
| 1.1rem, 1.15rem, 1.2rem, 1.3rem | `--font-lg` | Page headings, empty state titles |
| 1.4rem, 1.5rem, 1.8rem, 2.2rem, 2.4rem, 3rem, 4rem | `--font-xl` | Hero text, onboarding, startup screen (+ raw values for >1.5rem sizes like 3rem/4rem emoji) |

**Process:**
1. Add the 6 token variables to `:root`
2. Find-and-replace each `font-size` value with its mapped token
3. For the handful of outliers (3rem emoji, 4rem startup rabbit), keep raw values — these are one-off decorative sizes

---

## Implementation Order

1. **Design tokens** — Add type scale, surface elevation, shadow, border, z-index scale, and focus indicator tokens to `:root`. Remove `--bg-hover` and `--bg-input`. Rename `--radius` → `--radius-md`. This is additive, breaks nothing.
2. **Token migration** — Replace all `font-size` values (both rem and px) with the 6 tokens. Migrate `border-radius` raw values to radius tokens. Rename all 6 `--surface-2` references to `--bg-surface-2`. Replace `--bg-hover` → `--bg-surface`, `--bg-input` → `--bg-tertiary`. Tedious but mechanical. Test visually after.
3. **Background hierarchy** — Update background values on `.app__main`, `.app__section`, `.icon-rail`, `.settings-panel`, `.topbar`, `.hw-footer`. Add shadows. Migrate z-index raw values to tokens. This is when the app starts looking different.
4. **IconRail SVG icons** — Create `Icon.tsx`. Replace emoji with inline SVGs. Add active pill indicator, separator, and `aria-current="page"`.
5. **TopBar model dropdown** — Build the custom `<ModelDropdown>` component. This is the largest single piece of work.
6. **Tauri title bar overlay** ⚠️ — Install `@tauri-apps/plugin-os`, add `titleBarStyle: "Overlay"` to `tauri.conf.json`, add macOS padding CSS, replace `-webkit-app-region` with `data-tauri-drag-region`. Test manually — this changes window rendering fundamentally. **Rollback:** revert tauri.conf.json changes + CSS padding.
7. **Backend: `available_backends`** — Add field to `HardwareProfile` in Python + TypeScript. Detect by import availability.
8. **HardwareFooter** — Expand to two-group layout with unified memory display and dynamic backends indicator.
9. **CSS tooltip** — Add `[data-tooltip]` pattern. Apply to eject button, icon rail buttons.

### Testing Checklist

- [ ] All text in the app uses one of the 6 type scale tokens (grep for raw `font-size` values)
- [ ] `--font-xs` elements render at the intended size (not clamped by browser minimum)
- [ ] IconRail icons render identically on macOS and in browser dev tools
- [ ] IconRail active button has `aria-current="page"` attribute
- [ ] Active pill animates smoothly when switching sections
- [ ] Model dropdown opens/closes on click, closes on Escape and click-outside
- [ ] Model dropdown is keyboard navigable (ArrowDown/Up, Home/End, Enter, Escape)
- [ ] Model dropdown ARIA: trigger is `<div role="combobox" tabindex="0">`, panel has `role="listbox"`, options have `role="option"`
- [ ] Model dropdown doesn't overflow viewport on small windows
- [ ] Active section shown by purple pill on icon rail
- [ ] Settings panel shadow visible against canvas
- [ ] Footer shows "Unified Memory" on Apple Silicon, "VRAM | RAM" on NVIDIA
- [ ] macOS traffic lights (close/minimize/zoom) are visible and don't overlap the TopBar brand
- [ ] Tauri title bar drag still works on TopBar via `data-tauri-drag-region`
- [ ] Window resize to <1000px hides footer right group
- [ ] No `--bg-surface-2` references without a defined value in `:root` (all old `--surface-2` renamed)
- [ ] Pulse badge animation disabled when `prefers-reduced-motion: reduce` is active
- [ ] Model dropdown shows "No models yet" empty state when no models are downloaded
- [ ] Model dropdown tested with VoiceOver + Safari, VoiceOver + Chrome, and NVDA (if applicable)
- [ ] Footer separators (`|`) are `aria-hidden="true"` — screen reader doesn't announce "pipe"
- [ ] Footer backends indicator reflects actual available backends (not hardcoded)
- [ ] `trafficLightPosition` set in `tauri.conf.json` — traffic lights render at correct position
- [ ] Click-outside on model dropdown doesn't race with trigger button click
- [ ] All interactive elements have visible `:focus-visible` indicator (double-ring pattern)
- [ ] Focus indicator has 3:1 contrast ratio against all component backgrounds
- [ ] All z-index values use CSS custom property tokens (no raw numbers)
- [ ] Model dropdown returns focus to trigger button on close (Escape, Enter, click-outside)
- [ ] Dropdown options show distinct hover (background) vs keyboard-highlight (accent bar) states
- [ ] All animations respect `prefers-reduced-motion: reduce` (pill slide, dropdown open/close, badge pulse)
- [ ] Component shadows use token variables (`--shadow-sm/md/lg/up/down`), not inline `rgba()` values
- [ ] No `-webkit-app-region: drag` used alongside `data-tauri-drag-region` (Windows right-click bug)
- [ ] macOS: IconRail has `padding-top` clearing traffic lights — first nav button is fully visible
- [ ] macOS: `app--macos` body class applied correctly via Tauri platform check
- [ ] Radius tokens (`--radius-sm/md/lg/full`) used consistently — no raw `border-radius` values
- [ ] No remaining `--bg-hover` or `--bg-input` tokens — all migrated to `--bg-surface` / `--bg-tertiary`
- [ ] No remaining `--radius` (without suffix) tokens — all renamed to `--radius-md`
- [ ] No px-based `font-size` values — all mapped to font tokens
- [ ] CSS tooltip (`[data-tooltip]`) works on eject button hover — shows label above
- [ ] `@tauri-apps/plugin-os` registered in Rust and JS sides
- [ ] `HardwareProfile` TypeScript interface includes `available_backends: string[]`
- [ ] Tauri overlay rollback tested: removing `titleBarStyle` from config restores standard title bar
