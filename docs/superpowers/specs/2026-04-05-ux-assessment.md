# Flopsy UX Assessment

**Date:** 2026-04-05
**Method:** Interactive walkthrough (live app screenshots) + code audit + expert panel review
**Panel:** UX Designer, Accessibility Specialist, Frontend Engineer
**App version:** localhost:1420, DreamShaper 8 loaded, 1 gallery image
**Hardware:** Apple Silicon (arm), 18 GB unified memory, Apple Metal

---

## Executive Summary

Flopsy's core flows — generate, browse models, view gallery — are well-structured and usable. The dark-themed UI is clean, the information architecture is logical, and keyboard shortcuts exist for all primary navigation. The app does many things right: clear empty states, good metadata display, helpful status bar, and non-blocking generation via the job queue.

However, the assessment found **3 bugs**, **7 accessibility issues**, **5 usability gaps**, and **3 polish items**. The accessibility gaps are the most systemic: missing focus indicators, absent ARIA labels, and no keyboard-navigable path through the settings panel would make the app difficult to use without a mouse. The usability gaps — particularly no deletion confirmation, no seed-copy action, and no "remix" flow — represent missed opportunities that would meaningfully improve the creative workflow.

---

## Screen-by-Screen Findings

### 1. Generate View

The Generate view is the app's primary screen. The left sidebar contains all generation settings; the center shows the canvas (or an empty state); the bottom has the prompt input bar.

**What works well:**
- Model info section (name, description, VRAM requirements) gives immediate context
- Aspect ratio buttons (1:1, 4:3, 3:2, 16:9) with visual shape icons are intuitive
- Size multiplier (0.5x–1.5x) is a smart addition that lets users scale without losing the aspect ratio
- Pixel dimensions display with architecture info ("SD — native 512, max 768") builds trust
- Manual size override is available for power users
- Steps and Guidance Scale sliders with descriptive labels ("More steps = higher quality but slower")
- Cmd+Enter shortcut hint in the empty canvas is helpful and discoverable
- Negative prompt is hidden by default (reduces complexity for beginners) with a toggle button

**Issues found:**

| # | Issue | Severity | Details |
|---|-------|----------|---------|
| G1 | No visible loading state during generation | Usability | After clicking Generate, the canvas shows no spinner, progress bar, or "Generating..." message. The Queue panel (bottom-right) tracks progress, but users who haven't opened it won't see feedback. The Generate button itself doesn't change state. |
| G2 | Seed input lacks semantic label | Accessibility | The seed `<input type="number">` has no `<label>` element or `aria-label`. Screen readers won't announce what this input is for. The section heading "SEED" exists but isn't programmatically associated with the input. |
| G3 | Negative prompt toggle uses emoji-only label | Accessibility | The toggle button displays "⊖" with no visible text. It has a `title` attribute but no `aria-label`. Screen reader users hear "⊖, button" which is meaningless. |
| G4 | Settings panel not keyboard-navigable | Accessibility | Aspect ratio buttons, size multiplier buttons, and the orientation toggle have no `:focus-visible` styles. Tab order exists (elements are buttons) but there's no visual focus indicator. Keyboard users can't see where they are. |
| G5 | Orientation toggle not visible in current UI | Usability | The spec called for a landscape/portrait toggle, and the code implements one (hidden when ratio is 1:1), but it wasn't visible in the screenshot at the default 1:1 ratio. Users need to first select a non-square ratio to discover it exists. This is correct behavior but could benefit from a hint. |

---

### 2. Models View

The Models view is a two-panel layout: a browsable list on the left (Featured/Search tabs) with a detail panel on the right.

**What works well:**
- Featured/Search tab split is clean — most users want curated picks, power users want to search
- "Compatible only" filter checkbox is smart for the target hardware
- Model count displayed ("14 models") sets expectations
- Color-coded category badges (Beginner Friendly, Versatile, Best Anime, etc.) aid scanning
- "Local" green badge on downloaded models is immediately useful
- Detail panel shows: description, hearts/downloads, compatibility verdict, download button with variant info
- Compatibility message "Runs great on Apple Silicon (arm)" builds confidence
- Model thumbnails for downloaded models, placeholder gray for others

**Issues found:**

| # | Issue | Severity | Details |
|---|-------|----------|---------|
| M1 | Model thumbnails missing for undownloaded models | Polish | Gray placeholder boxes for 10+ models create a visually flat, hard-to-scan list. Even a colored gradient or model-type icon (e.g., camera for photorealistic, brush for artistic) would improve scanability. |
| M2 | Download size not prominent enough | Usability | Model sizes (2.1–22.5 GB) are shown in small gray text below the description. For a desktop app where downloads take minutes, the size should be more prominent — especially since FLUX models are 22.5 GB. Users may start a download without realizing the commitment. |
| M3 | No download progress visible in the model list | Usability | Once a download starts, there's no progress indicator on the model card itself. Users must watch for a different signal (likely a toast or separate UI). |

---

### 3. Gallery View

The Gallery displays generated images in a grid. Clicking an image opens a lightbox with metadata and post-processing actions.

**What works well:**
- Image cards show prompt text, model name, and generation time — useful for quick scanning
- Lightbox metadata is comprehensive: model, dimensions, steps, CFG, seed, time
- Post-processing buttons (2x, 4x, 8x upscale, Fix Faces, Enhance) are well-organized and clearly labeled
- "Enhance" button uses green accent to stand out as the recommended action
- Delete button is red (correct danger signaling)
- Empty state ("Your generations will appear here") is friendly and includes navigation hint

**Issues found:**

| # | Issue | Severity | Details |
|---|-------|----------|---------|
| GA1 | No deletion confirmation | Usability | Clicking "Delete" in the lightbox immediately deletes the image with no confirmation dialog. One misclick destroys a generation permanently. This is the highest-priority usability fix. |
| GA2 | Seed and metadata not copyable | Usability | Metadata tags (seed value, model name, dimensions) are rendered as styled spans with no text selection enabled. Users who want to reproduce a generation must memorize or screenshot the seed — they can't select and copy it. |
| GA3 | No "remix" or "use same settings" action | Usability | The lightbox shows all generation parameters but provides no way to reuse them. A "Remix" button that pre-fills the Generate form with the same model, prompt, seed, dimensions, steps, and CFG would significantly improve the iterative workflow. |
| GA4 | Gallery grid doesn't indicate post-processing state | Polish | After upscaling or enhancing an image, the gallery card doesn't show a badge or icon to indicate the image has been post-processed. Users can't tell which images are original vs. enhanced without opening each one. |

---

### 4. Queue Panel

The Queue appears as a floating card in the bottom-right corner, toggled by the sidebar QUEUE button.

**What works well:**
- Non-intrusive floating panel design doesn't take over the UI
- "No active jobs" empty state is clear
- Panel persists across views so users can monitor jobs from any screen

**Issues found:**

| # | Issue | Severity | Details |
|---|-------|----------|---------|
| Q1 | Close button renders `\u2715` as literal text | Bug | The close button displays the 6-character string "\u2715" instead of the ✕ character. The JSX string literal isn't being interpreted as Unicode. Same bug appears on cancel buttons for job cards (lines 32, 57, 62 in QueuePanel.tsx). |
| Q2 | Panel lacks ARIA roles | Accessibility | No `role="region"`, no `aria-label="Job Queue"`, no `role="list"` on the job list. Screen readers have no semantic understanding of this panel. |
| Q3 | No focus management on panel open | Accessibility | Opening the Queue panel doesn't move focus into it. Keyboard users have no way to know the panel appeared or to navigate to it without Tab-walking through the entire page. Pressing Escape doesn't close it. |
| Q4 | No job history view | Usability | The panel shows only active jobs. Completed/failed jobs disappear after 5 seconds with no way to review them. A "History" tab or link to a history view would help users track what happened — especially for failed jobs where they need to see the error. |

---

### 5. Settings View

**Issues found:**

| # | Issue | Severity | Details |
|---|-------|----------|---------|
| S1 | Settings page is a placeholder | Polish | Shows "Coming soon" with a gear icon. This is expected for an MVP, but the nav item should either be removed or visually deprioritized (grayed out, moved to bottom) so users don't navigate there expecting content. |

---

### 6. Global / Cross-Cutting

**What works well:**
- Status bar (Connected, Apple Silicon, VRAM, RAM, Metal) is genuinely useful for a GPU-intensive app
- Dark theme is appropriate for creative/image-generation work
- Keyboard shortcuts (⌘1, ⌘2, ⌘M, ⌘,) cover all primary navigation
- Model selector in the header is accessible from every view
- "Get Models →" link provides cross-navigation from any screen

**Issues found:**

| # | Issue | Severity | Details |
|---|-------|----------|---------|
| X1 | No global `:focus-visible` styles for buttons | Accessibility | Only 5 interactive elements in the entire app have focus styles. All sidebar nav buttons, ratio buttons, multiplier buttons, gallery buttons, and queue buttons have zero visual focus indicator. This is the most systemic accessibility issue. |
| X2 | `--text-muted` color contrast is borderline | Accessibility | `#5e5e72` on `#0f0f13` yields ~5.1:1 contrast ratio. Passes WCAG AA minimum (4.5:1) but is borderline for users with low vision. This color is used in 109 places for descriptions, hints, and labels. |
| X3 | Hardcoded colors in CSS | Polish | Several selectors use hardcoded hex values (e.g., `#dc2626` for red/danger, `rgba(220, 38, 38, 0.1)` for hover states) instead of CSS variables. Makes future theming or light mode difficult. |

---

## Expert Panel Assessment

### UX Designer

Flopsy's information architecture is sound — the 4-section split (Generate, Models, Gallery, Queue) maps cleanly to the user's mental model. The Generate view's left-panel settings + center canvas + bottom prompt bar is a well-established pattern from tools like Midjourney and ComfyUI.

**Top concern: The iterative creative loop is broken.** Image generation is inherently iterative — users generate, evaluate, tweak, re-generate. The Gallery lightbox shows all the parameters but provides no path back to the Generate form with those settings. Adding a "Remix" button would close this loop and is the single highest-impact UX improvement for the creative workflow.

**Secondary concern: Destructive actions lack guardrails.** No deletion confirmation in the gallery means one accidental click destroys a generation. For a tool where outputs take 5-120 seconds to produce, this is a significant pain point.

### Accessibility Specialist

The app has serious keyboard accessibility gaps. The primary issue is the **complete absence of focus indicators on most interactive elements**. A keyboard-only user cannot navigate the settings panel, cancel a queued job, or interact with the gallery lightbox — they literally cannot see where focus is.

**Mandatory fixes (WCAG 2.1 AA violations):**
1. Add `:focus-visible` styles to ALL interactive elements (buttons, inputs, links). A single global rule would fix 90% of this.
2. Add `aria-label` to the negative prompt toggle button and the seed input.
3. Add ARIA roles to the Queue panel (`role="region"`, `aria-label`).
4. Move focus into the Queue panel when it opens; add Escape-to-close.

**Recommended (WCAG AAA / best practice):**
5. Increase `--text-muted` contrast to 7:1+ ratio.
6. Add `aria-live="polite"` to the Queue panel's job list so screen readers announce new/completed jobs.
7. Add skip-nav link for keyboard users to jump past the sidebar.

### Frontend Engineer

The codebase is clean — React hooks, TypeScript strict mode, CSS variables for theming. The bugs I found are minor and easy to fix.

**The `\u2715` bug** (QueuePanel.tsx) is a JSX string literal issue. In JSX, `\u2715` inside `{}` tags is interpreted literally, not as Unicode. Fix: use `{"\u2715"}` (string expression) or the character directly: `×`.

**Focus styles** are the biggest technical debt. Rather than adding `:focus-visible` to each button class individually, add one global rule in `styles.css`:
```css
:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}
```
This gives every focusable element a visible indicator immediately. Override specific elements only where the default doesn't look right.

**Settings state management** (useState + prop drilling in App.tsx) is fine for now but will become painful if Gallery needs access to settings for the "Remix" feature. Consider moving to React Context or a lightweight store when that feature is built.

---

## Prioritized Action Items

### Critical (fix before any public release)

1. **Add global `:focus-visible` styles** — One CSS rule, fixes the most widespread accessibility violation. (X1)
2. **Add deletion confirmation to Gallery** — `window.confirm()` is a one-line fix that prevents data loss. (GA1)
3. **Fix `\u2715` Unicode rendering bug in QueuePanel** — Replace JSX string literal with `{"\u2715"}` or `{"×"}` in 3 locations. (Q1)

### High (significant UX improvement)

4. **Add "Remix" button to Gallery lightbox** — Pre-fills Generate form with the image's original parameters. Closes the iterative creative loop. (GA3)
5. **Add `aria-label` to negative prompt toggle and seed input** — Two attributes, fixes two screen reader issues. (G2, G3)
6. **Make gallery metadata selectable/copyable** — Add `user-select: text` CSS rule + "Copy Seed" button. (GA2)
7. **Add ARIA roles and focus management to Queue panel** — `role="region"`, `aria-label`, focus-on-open, Escape-to-close. (Q2, Q3)

### Medium (quality of life)

8. **Add loading state to Generate view during generation** — Spinner or progress overlay on the canvas. (G1)
9. **Add job history to Queue panel** — Tab or expandable section showing recent completed/failed jobs. (Q4)
10. **Increase `--text-muted` contrast** — Lighten from `#5e5e72` to `#7a7a8f` or higher. (X2)
11. **Show download size more prominently in Models** — Larger font, warning icon for >10GB models. (M2)

### Low (polish)

12. **Replace hardcoded CSS colors with variables** — Consolidate `#dc2626` → `var(--danger)`. (X3)
13. **Add model-type placeholder icons** — Replace gray boxes for undownloaded models. (M1)
14. **Add post-processing badge to gallery cards** — Small icon for upscaled/enhanced images. (GA4)
15. **Deprioritize Settings nav item** — Gray out or add "(Coming Soon)" suffix. (S1)

---

## What Flopsy Gets Right

This assessment focused on issues, but the app does many things well that are worth noting:

- **Empty states are handled everywhere** — Generate, Gallery, Queue all have friendly, helpful empty states with clear calls to action
- **Hardware awareness** — The status bar, model compatibility checks, and VRAM display show users their system capabilities upfront, preventing frustrating "why won't this work" moments
- **Non-blocking generation** — The job queue lets users queue multiple jobs and continue browsing. This is a significant UX advantage over tools that lock the UI during generation
- **Comprehensive metadata** — Gallery images store and display all generation parameters, making reproduction possible
- **Keyboard shortcuts** — All primary navigation has keyboard shortcuts (⌘1, ⌘2, ⌘M, ⌘,), plus ⌘+Enter for generation
- **Progressive disclosure** — Settings panel shows common controls first (ratio, size) and tucks advanced options (manual dimensions, seed) below. Negative prompt is hidden by default
- **Descriptive labels** — Sliders include contextual guidance ("More steps = higher quality but slower", "Higher = more literal, lower = more creative")
