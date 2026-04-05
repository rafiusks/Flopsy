# Aspect Ratio Presets — Build Spec

**Date:** 2026-04-05
**Status:** Ready to build
**Scope:** Replace the flat resolution preset grid in SettingsPanel with an aspect ratio picker. Users select a ratio (1:1, 4:3, 3:2, 16:9) and toggle between landscape/portrait orientation to get the reverse ratios (3:4, 2:3, 9:16). Pixel dimensions are computed per-architecture with an area-preserving formula and displayed below the buttons. No backend changes required — this is a frontend-only feature.
**Target hardware:** Apple Silicon Mac, 24 GB unified memory, macOS 14+
**Prerequisite:** Working SettingsPanel with existing resolution presets

---

## Context

Flopsy's SettingsPanel currently shows a flat grid of resolution presets per architecture:

```
SD:   512×512, 512×768, 768×512, 768×768
SDXL: 1024×1024, 1024×1280, 1280×1024, 768×1024, 1024×768
SD3:  1024×1024, 1024×1280, 1280×1024, 768×1024, 1024×768
FLUX: 1024×1024, 512×512, 768×1024, 1024×768
```

Problems:

1. **Users think in ratios, not pixels.** A photographer wants 3:2 for landscape shots, a social media creator wants 9:16 for Stories. They don't want to calculate which pixel dimensions match their model architecture.
2. **No orientation toggle.** To go from landscape to portrait, users must find and click a different preset (1024×768 → 768×1024). There's no visual connection between the two.
3. **Presets don't cover common ratios.** 16:9 (cinematic), 3:2 (DSLR), 2:3 (portrait print) are missing entirely. Users must manually type dimensions.
4. **No pixel dimension feedback.** Users see ratio buttons but don't know the actual pixel dimensions until they look at the width/height fields — which matters for VRAM usage and quality.

---

## Design

### Aspect Ratio Selector

Replace `RESOLUTION_PRESETS` with `ASPECT_RATIOS` — a list of named ratios. Each ratio resolves to concrete pixel dimensions based on the current model's architecture and its native resolution.

```
┌──────────────────────────────────────────────────────┐
│ Aspect Ratio                                         │
│                                                      │
│  ┌──────┐ ┌──────┐ ┌──────┐ ┌──────┐                │
│  │ 1:1  │ │ 4:3  │ │ 3:2  │ │16:9  │                │
│  │  □   │ │  ▬   │ │  ▬   │ │ ━━━  │                │
│  └──────┘ └──────┘ └──────┘ └──────┘                │
│                                                      │
│  🔄 Landscape ←→ Portrait                           │
│                                                      │
│  1024 × 768 px                                       │
│  ────────────                                        │
│  (SD XL — native 1024, max 1536)                    │
└──────────────────────────────────────────────────────┘
```

**Interaction model:**

1. User selects a ratio button (e.g., "3:2")
2. Pixel dimensions are computed for the active model architecture
3. Dimensions shown below the buttons
4. Orientation toggle flips width ↔ height (landscape ↔ portrait)
5. Square ratios (1:1) disable the orientation toggle
6. Width/height fields still exist for manual override — selecting a manual value deselects any active ratio

### Orientation Toggle

A single toggle with three states represented by orientation:
- **Landscape** (width > height) — default for non-square ratios
- **Portrait** (height > width) — flips the dimensions
- **Square** (width = height) — auto-set when 1:1 is selected, toggle disabled

The toggle is a simple swap button (🔄 icon or similar). Clicking it swaps width ↔ height. The active ratio stays the same — only orientation changes.

---

## Architecture

### Ratio → Pixel Resolution

Each ratio maps to a **base dimension** — the longest side — which depends on the model architecture's native training resolution. The shorter side is computed from the ratio, then snapped to the nearest multiple of 8 (required by all diffusion models for latent space alignment).

```typescript
/**
 * Snap a dimension to the nearest multiple of 8.
 * All diffusion architectures encode at 8:1 spatial compression
 * (pixel → latent), so dimensions must be multiples of 8.
 */
function snapTo8(value: number): number {
  return Math.max(8, Math.round(value / 8) * 8);
}
```

**Architecture base dimensions** (derived from `RESOLUTION_LIMITS` in engine.py):

| Arch | Native | Max | Base (long side) |
|------|--------|-----|------------------|
| sd   | 512    | 768 | 512              |
| sdxl | 1024   | 1536| 1024             |
| sd3  | 1024   | 1536| 1024             |
| flux | 1024   | 1536| 1024             |

The base is the native training resolution. Using native (not max) as the base produces optimal quality — models generate best at their training resolution. Users who want larger can still manually type dimensions up to the max.

**Resolution computation:**

```typescript
interface AspectRatio {
  /** Display label, e.g. "16:9" */
  label: string;
  /** Ratio as width:height (always expressed landscape-first) */
  w: number;
  h: number;
}

const ASPECT_RATIOS: AspectRatio[] = [
  { label: "1:1",  w: 1,  h: 1  },
  { label: "4:3",  w: 4,  h: 3  },
  { label: "3:2",  w: 3,  h: 2  },
  { label: "16:9", w: 16, h: 9  },
  { label: "9:16", w: 9,  h: 16 },
  { label: "2:3",  w: 2,  h: 3  },
];
```

Wait — the list above mixes orientations. 9:16 and 2:3 are portrait versions of 16:9 and 3:2. This creates redundancy: if there's an orientation toggle, we shouldn't also have explicit portrait ratios.

**Revised approach:** Define ratios in landscape-first normal form (w ≥ h). Portrait ratios are handled by the orientation toggle, not by separate ratio entries.

```typescript
const ASPECT_RATIOS: AspectRatio[] = [
  { label: "1:1",  w: 1,  h: 1  },
  { label: "4:3",  w: 4,  h: 3  },
  { label: "3:2",  w: 3,  h: 2  },
  { label: "16:9", w: 16, h: 9  },
];
```

Portrait (9:16, 2:3, 3:4) is achieved by selecting the landscape ratio and flipping to portrait orientation. This keeps the button count low and makes the mental model consistent.

**Computing pixel dimensions from a ratio:**

```typescript
/** Architecture base dimensions — native training resolution. */
const ARCH_BASE: Record<string, number> = {
  sd:   512,
  sdxl: 1024,
  sd3:  1024,
  flux: 1024,
};

/** Architecture max dimension per side (hard ceiling). */
const ARCH_MAX: Record<string, number> = {
  sd:   768,
  sdxl: 1536,
  sd3:  1536,
  flux: 1536,
};

type Orientation = "landscape" | "portrait" | "square";

/**
 * Compute pixel dimensions for a given aspect ratio + architecture.
 *
 * Strategy: fit the ratio into the architecture's native resolution
 * such that the total pixel count is close to base². This preserves
 * the model's trained pixel budget while matching the user's ratio.
 *
 * Example: 16:9 on SDXL (base 1024)
 *   target_area = 1024² = 1,048,576
 *   w = sqrt(target_area * 16/9) = sqrt(1,864,135) ≈ 1365 → snap to 1368
 *   h = sqrt(target_area * 9/16) = sqrt(589,824)  ≈ 768  → snap to 768
 *   But 1368 > max 1536? No, 1368 < 1536 ✓
 *
 * If either dimension exceeds arch max, clamp to max and recompute
 * the other from the ratio.
 */
function computeDimensions(
  ratio: AspectRatio,
  arch: string,
  orientation: Orientation,
): { width: number; height: number } {
  const base = ARCH_BASE[arch] ?? 1024;
  const max = ARCH_MAX[arch] ?? 1536;
  const targetArea = base * base;

  // Determine effective ratio based on orientation
  let rw = ratio.w;
  let rh = ratio.h;
  if (orientation === "portrait") {
    [rw, rh] = [rh, rw];
  }
  // "square" uses ratio as-is (only valid for 1:1)

  // Compute dimensions that preserve target area
  let width = Math.sqrt(targetArea * (rw / rh));
  let height = Math.sqrt(targetArea * (rh / rw));

  // Snap to multiple of 8
  width = snapTo8(width);
  height = snapTo8(height);

  // Clamp to architecture max
  if (width > max) {
    width = max;
    height = snapTo8(width * (rh / rw));
  }
  if (height > max) {
    height = max;
    width = snapTo8(height * (rw / rh));
  }

  // Floor to minimum 128 (server validation lower bound)
  width = Math.max(128, width);
  height = Math.max(128, height);

  return { width, height };
}
```

### Pre-computed Dimension Table

For clarity and debugging, here are the expected outputs for all ratio × arch × orientation combinations:

#### SD (base 512, max 768)

| Ratio | Landscape (W×H) | Portrait (W×H) |
|-------|------------------|-----------------|
| 1:1   | 512 × 512        | 512 × 512       |
| 4:3   | 592 × 440        | 440 × 592       |
| 3:2   | 624 × 416        | 416 × 624       |
| 16:9  | 680 × 384        | 384 × 680       |

#### SDXL / SD3 / FLUX (base 1024, max 1536)

| Ratio | Landscape (W×H) | Portrait (W×H) |
|-------|------------------|-----------------|
| 1:1   | 1024 × 1024      | 1024 × 1024     |
| 4:3   | 1184 × 888       | 888 × 1184      |
| 3:2   | 1256 × 840       | 840 × 1256      |
| 16:9  | 1368 × 768       | 768 × 1368      |

All values are multiples of 8 ✓. All values within arch max ✓.

---

## File Changes

### `src/components/SettingsPanel.tsx` — Main Changes

This is the only file with significant changes. The existing `RESOLUTION_PRESETS` constant and its grid rendering are replaced with the new aspect ratio system.

#### State Changes

Add `selectedRatio` and `orientation` to `GenerationSettings`:

```typescript
// In the interface (defined in App.tsx or a shared types file):
export interface GenerationSettings {
  width: number;
  height: number;
  steps: number;
  guidanceScale: number;
  seed: number | null;
  // NEW:
  selectedRatio: string | null;   // e.g. "16:9", null = custom/manual
  orientation: Orientation;       // "landscape" | "portrait" | "square"
}
```

Default values when a model is selected:

```typescript
// In App.tsx, when syncing settings to a new model:
const defaultSettings: GenerationSettings = {
  width: model.default_width,
  height: model.default_height,
  steps: model.default_steps,
  guidanceScale: model.default_guidance_scale,
  seed: null,
  selectedRatio: "1:1",          // Default to square (matches most model defaults)
  orientation: "square",
};
```

#### Replace RESOLUTION_PRESETS

Remove the existing `RESOLUTION_PRESETS` object entirely. Replace with:

```typescript
const ASPECT_RATIOS: AspectRatio[] = [
  { label: "1:1",  w: 1,  h: 1  },
  { label: "4:3",  w: 4,  h: 3  },
  { label: "3:2",  w: 3,  h: 2  },
  { label: "16:9", w: 16, h: 9  },
];

// Helper functions: snapTo8, computeDimensions (as defined above)
```

#### Ratio Button Grid

Replace the resolution preset grid with ratio buttons:

```tsx
{/* Aspect Ratio Section */}
<div className="settings-panel__section">
  <label className="settings-panel__label">Aspect Ratio</label>

  <div className="settings-panel__ratio-grid">
    {ASPECT_RATIOS.map((ratio) => {
      const isActive = settings.selectedRatio === ratio.label;
      return (
        <button
          key={ratio.label}
          className={`settings-panel__ratio-btn ${isActive ? "settings-panel__ratio-btn--active" : ""}`}
          onClick={() => handleRatioSelect(ratio)}
          title={`${ratio.label} aspect ratio`}
        >
          <RatioIcon w={ratio.w} h={ratio.h} />
          <span>{ratio.label}</span>
        </button>
      );
    })}
  </div>

  {/* Orientation toggle — disabled for square ratios */}
  {settings.selectedRatio && settings.selectedRatio !== "1:1" && (
    <button
      className="settings-panel__orientation-toggle"
      onClick={handleOrientationToggle}
      title={`Switch to ${settings.orientation === "landscape" ? "portrait" : "landscape"}`}
    >
      <SwapIcon />
      <span>
        {settings.orientation === "landscape" ? "Landscape" : "Portrait"}
      </span>
    </button>
  )}

  {/* Pixel dimensions display */}
  <div className="settings-panel__dimensions">
    <span className="settings-panel__dimensions-value">
      {settings.width} × {settings.height} px
    </span>
    {selectedModel && (
      <span className="settings-panel__dimensions-info">
        {selectedModel.arch.toUpperCase()} — native {ARCH_BASE[selectedModel.arch]},
        max {ARCH_MAX[selectedModel.arch]}
      </span>
    )}
  </div>
</div>
```

#### Event Handlers

```typescript
function handleRatioSelect(ratio: AspectRatio) {
  const isSquare = ratio.w === ratio.h;
  const orientation: Orientation = isSquare
    ? "square"
    : settings.orientation === "square"
      ? "landscape"  // Coming from 1:1, default to landscape
      : settings.orientation;  // Preserve current orientation

  const { width, height } = computeDimensions(
    ratio,
    selectedModel?.arch ?? "sdxl",
    orientation,
  );

  onSettingsChange({
    ...settings,
    width,
    height,
    selectedRatio: ratio.label,
    orientation,
  });
}

function handleOrientationToggle() {
  const newOrientation: Orientation =
    settings.orientation === "landscape" ? "portrait" : "landscape";

  // Find the active ratio definition
  const ratio = ASPECT_RATIOS.find((r) => r.label === settings.selectedRatio);
  if (!ratio) return;

  const { width, height } = computeDimensions(
    ratio,
    selectedModel?.arch ?? "sdxl",
    newOrientation,
  );

  onSettingsChange({
    ...settings,
    width,
    height,
    orientation: newOrientation,
  });
}
```

#### Manual Width/Height Override

The existing width/height number inputs remain for advanced users. When a user manually changes width or height, clear the selected ratio:

```typescript
function handleManualDimensionChange(
  field: "width" | "height",
  value: number,
) {
  onSettingsChange({
    ...settings,
    [field]: snapTo8(value),
    selectedRatio: null,  // Deselect ratio — user is in manual mode
  });
}
```

#### Ratio Icon Component

Small visual icon showing the ratio's shape inside a fixed bounding box:

```tsx
/**
 * Visual ratio icon — shows a proportional rectangle inside a
 * fixed square bounding box. Gives users an instant visual sense
 * of the ratio's shape without needing to read the label.
 */
function RatioIcon({ w, h }: { w: number; h: number }) {
  const maxSize = 24;  // Bounding box in px
  const aspect = w / h;

  let iconW: number;
  let iconH: number;

  if (aspect >= 1) {
    // Landscape or square — width fills bounding box
    iconW = maxSize;
    iconH = Math.round(maxSize / aspect);
  } else {
    // Portrait — height fills bounding box
    iconH = maxSize;
    iconW = Math.round(maxSize * aspect);
  }

  return (
    <div
      className="ratio-icon"
      style={{
        width: maxSize,
        height: maxSize,
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
      }}
    >
      <div
        className="ratio-icon__shape"
        style={{
          width: iconW,
          height: iconH,
          border: "2px solid currentColor",
          borderRadius: 2,
        }}
      />
    </div>
  );
}
```

### `src/components/SettingsPanel.css` — New Styles

```css
/* Ratio button grid — horizontal scroll on narrow panels */
.settings-panel__ratio-grid {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.settings-panel__ratio-btn {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  padding: 8px 12px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--bg-secondary);
  color: var(--text-secondary);
  cursor: pointer;
  font-size: 12px;
  font-weight: 500;
  transition: border-color 0.15s, background-color 0.15s;
  min-width: 56px;
}

.settings-panel__ratio-btn:hover {
  border-color: var(--border-subtle);
  background: var(--bg-tertiary);
}

.settings-panel__ratio-btn--active {
  border-color: var(--accent);
  background: var(--accent-subtle);
  color: var(--accent);
}

/* Orientation toggle */
.settings-panel__orientation-toggle {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 12px;
  margin-top: 8px;
  border: 1px solid var(--border);
  border-radius: 6px;
  background: var(--bg-secondary);
  color: var(--text-secondary);
  cursor: pointer;
  font-size: 13px;
  transition: background-color 0.15s;
}

.settings-panel__orientation-toggle:hover {
  background: var(--bg-tertiary);
}

/* Pixel dimensions display */
.settings-panel__dimensions {
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin-top: 8px;
}

.settings-panel__dimensions-value {
  font-size: 14px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  color: var(--text-primary);
}

.settings-panel__dimensions-info {
  font-size: 11px;
  color: var(--text-muted);
}
```

### `src/App.tsx` — Settings State Default

Update the default settings initialization when a model is selected:

```typescript
// Existing: syncs width/height/steps/guidanceScale from model defaults
// Add: selectedRatio and orientation

const isSquare = model.default_width === model.default_height;
const isLandscape = model.default_width > model.default_height;

setSettings({
  width: model.default_width,
  height: model.default_height,
  steps: model.default_steps,
  guidanceScale: model.default_guidance_scale,
  seed: null,
  selectedRatio: isSquare ? "1:1" : null,  // Match default dims to a ratio if possible
  orientation: isSquare ? "square" : isLandscape ? "landscape" : "portrait",
});
```

### Files NOT Changed

- **`backend/`** — No backend changes. Resolution limits and clamping in `engine.py` remain unchanged. The frontend computes dimensions within these limits; the backend enforces them as a safety net.
- **`src/lib/api.ts`** — No API changes. `GenerateRequest` already accepts `width` and `height` as optional numbers.
- **`src/hooks/useJobQueue.ts`** — No changes. The queue hook sends whatever `width`/`height` the settings provide.
- **`src/components/GenerateView.tsx`** — No changes. It already reads `settings.width` and `settings.height` from the parent.

---

## Dependencies

None. This feature uses only existing React + TypeScript + CSS.

---

## Implementation Order

### Phase 1: Core Logic (Day 1)
1. Define `AspectRatio` type, `ASPECT_RATIOS` array, `ARCH_BASE`, `ARCH_MAX` constants
2. Implement `snapTo8()` and `computeDimensions()` functions
3. Add `selectedRatio` and `orientation` to `GenerationSettings` interface
4. Unit-verify `computeDimensions` output against the pre-computed dimension table

### Phase 2: UI Components (Day 2)
5. Implement `RatioIcon` component
6. Replace resolution preset grid with ratio button grid in SettingsPanel
7. Add orientation toggle button (hidden for 1:1)
8. Add pixel dimensions display with arch info
9. Style all new elements (CSS)

### Phase 3: Integration (Day 3)
10. Wire `handleRatioSelect` and `handleOrientationToggle` event handlers
11. Wire manual dimension override to clear `selectedRatio`
12. Update App.tsx default settings to include `selectedRatio` and `orientation`
13. Match default model dimensions to closest ratio on model selection
14. Test: select each ratio + orientation combo, verify dimensions match table

### Phase 4: Polish (Day 4)
15. Keyboard accessibility: arrow keys to navigate ratio buttons, Enter to select
16. Persist selected ratio/orientation in settings (so it survives tab switches)
17. Handle edge case: model arch changes while a ratio is selected → recompute dimensions
18. Test: full flow — select model, pick ratio, toggle orientation, generate, verify output resolution

---

## Testing Checklist

### Functional — Ratio Computation
- [ ] `snapTo8(513)` → 512, `snapTo8(516)` → 520, `snapTo8(512)` → 512
- [ ] 1:1 on SD → 512×512
- [ ] 1:1 on SDXL → 1024×1024
- [ ] 16:9 landscape on SDXL → 1368×768
- [ ] 16:9 portrait on SDXL → 768×1368
- [ ] 3:2 landscape on SD → 624×416
- [ ] 4:3 portrait on SD → 440×592
- [ ] All computed dimensions are multiples of 8
- [ ] No computed dimension exceeds arch max
- [ ] No computed dimension is below 128

### Functional — UI Interaction
- [ ] Clicking a ratio button selects it (visual active state)
- [ ] Clicking the same ratio button again keeps it selected (not toggle-off)
- [ ] Orientation toggle swaps width ↔ height
- [ ] Orientation toggle hidden when 1:1 is selected
- [ ] Orientation toggle shows "Landscape" or "Portrait" label
- [ ] Pixel dimensions display updates immediately on ratio/orientation change
- [ ] Manually editing width or height deselects the active ratio
- [ ] Switching models recomputes dimensions for the new architecture
- [ ] Switching from a non-square ratio to 1:1 sets orientation to "square"
- [ ] Switching from 1:1 to a non-square ratio defaults to landscape orientation
- [ ] Previously selected orientation (landscape/portrait) is preserved when switching between non-square ratios

### Functional — Generation Integration
- [ ] Generating with a ratio preset sends correct width/height to backend
- [ ] Backend does not clamp dimensions (frontend already within limits)
- [ ] Generated image has the expected aspect ratio
- [ ] Gallery shows the generated image at the correct ratio

### Edge Cases
- [ ] Unknown model arch → falls back to SDXL base (1024)
- [ ] Very extreme ratio (16:9 on SD): verify shortest dimension ≥ 128
- [ ] Model with non-square defaults (e.g., FLUX schnell 512×512): selectedRatio=1:1 on mount

### Build
- [ ] `npm run build` passes (TypeScript strict mode)
- [ ] No unused imports or variables (strict TS)
- [ ] Styles render correctly in both light and dark themes

---

## Known Limitations

- **Only 4 base ratios.** The initial set (1:1, 4:3, 3:2, 16:9) covers the most common use cases. Additional ratios (21:9 ultrawide, 5:4, etc.) can be added to the `ASPECT_RATIOS` array with no code changes — the computation is fully generic.
- **Area-preserving strategy may not match all model optimal resolutions.** Some models are fine-tuned at specific resolutions (e.g., SDXL Turbo at 512×512). The area-preserving formula produces dimensions that maintain pixel budget but may differ from model-specific optimal resolutions. Users can always override manually.
- **No "Custom" ratio entry.** Users who want e.g. 7:5 must type dimensions manually. A custom ratio input field could be added later.
- **`ARCH_BASE`/`ARCH_MAX` duplicate backend `RESOLUTION_LIMITS`.** If the backend limits change (e.g., a new architecture), the frontend constants must be updated manually. The backend enforces limits regardless, so the worst case is a clamping warning — not a crash. A future improvement could expose limits via `GET /api/resolution-limits` and fetch them at startup.
- **Portrait preference lost through 1:1 transition.** If the user is in portrait mode, selects 1:1 (which forces "square"), then selects a non-square ratio, orientation defaults back to landscape. The previous portrait preference is lost because 1:1 overwrites `orientation` to "square". A future refinement could store the last non-square orientation separately and restore it.
- **Ratio state not persisted across sessions.** `selectedRatio` and `orientation` live in React state and reset when the app restarts. If settings persistence is added later (e.g., localStorage or backend config), these fields should be included.

---

## Scope Exclusions

1. **No backend changes** — resolution computation is entirely frontend; backend limits are unchanged
2. **No new presets for specific models** — all ratios are architecture-generic
3. **No VRAM estimation by resolution** — could show "estimated VRAM" but that's a separate feature
4. **No drag-to-resize canvas** — the ratio selector replaces the preset grid, not the entire resolution UX
5. **No lock-ratio mode for manual input** — typing width doesn't auto-compute height from the locked ratio (future feature)
