# Review: Shell Redesign Spec

**Artifact:** `docs/superpowers/specs/2026-04-05-shell-redesign.md`
**Panel:** UX Designer, Frontend Developer, Apple Silicon Engineer, Accessibility Specialist
**Mode:** Deep review loop (web research per panelist before each round)
**Rounds:** 5
**Date:** 2026-04-05

---

## Loop Progression

| Round | Verdict | Findings | Critical | Major | Minor | Suggestion |
|-------|---------|----------|----------|-------|-------|------------|
| 1 | REVISE AND RESUBMIT | 13 | 0 | 4 | 6 | 3 |
| 2 | REVISE AND RESUBMIT | 12 | 0 | 4 | 6 | 2 |
| 3 | REVISE AND RESUBMIT | 7 | 0 | 2 | 3 | 2 |
| 4 | PASS WITH CONDITIONS | 6 | 0 | 0 | 4 | 2 |
| 5 | **PASS WITH CONDITIONS** | 5 | 1 | 0 | 2 | 1 |

Final verdict: **PASS WITH CONDITIONS** — the Round 5 Critical finding (traffic light overlap on IconRail) was applied immediately. The remaining conditions are minor testing items.

---

## Final Review (Round 5)

### UX Designer

**Research context:**
- Studied LM Studio, VS Code, and Figma sidebar patterns for nav rail + traffic light coexistence
- Reviewed dark theme surface elevation patterns from Material Design 3 and Atlassian's design system
- Analyzed custom dropdown UX patterns from Radix UI and Headless UI

**Findings:**
No new issues found in Round 5. The spec now comprehensively covers: type scale with 6 tokens, surface elevation with proper luminance separation, dropdown with empty state/hover/keyboard/focus restoration, and all animation states. The implementation order is sound and the testing checklist is thorough.

Previous rounds addressed: dropdown close animation (R2), hover vs keyboard states (R3), shadow token consistency (R4), stale "keyboard hints" reference (R5).

### Frontend Developer

**Research context:**
- Researched Tauri 2 `data-tauri-drag-region` known issues and platform-specific behavior
- Analyzed z-index stacking context best practices for centralized token systems
- Reviewed SVG icon component patterns (inline vs sprite, multi-path support)
- Studied `requestAnimationFrame` + `useEffect` cleanup patterns in React

**Findings:**

🔴 **Critical — Traffic lights overlap IconRail, not TopBar** (R5, applied)
With `titleBarStyle: "Overlay"`, macOS traffic lights render at (12,18)-(68,18) which is on top of the 56px-wide IconRail, not the TopBar. The spec originally put 78px padding on `.topbar` — the wrong component. Fixed: IconRail gets `padding-top: 40px` on macOS (via `app--macos` body class), TopBar gets modest 16px left buffer.

Other findings applied across rounds:
- Multi-path `<Icon>` component using `string[]` instead of single string (R2)
- Dynamic pill indicator using `offsetTop` refs instead of magic `52px` number (R2)
- Click-outside `useEffect` cleanup bug — nested `requestAnimationFrame` return doesn't reach React cleanup (R3)
- `--radius-sm/md/lg/full` tokens added (R5)
- `.topbar__select` stale focus-visible selector removed (R5)
- z-index centralized as `--z-canvas/panel/rail/dropdown/queue/overlay` tokens (R3)
- Shadow tokens `--shadow-up/down` added for directional edges (R4)
- Token naming consistency: `--bg-surface` prefix (R2)

### Apple Silicon Engineer

**Research context:**
- Researched Tauri 2 `trafficLightPosition` config and `set_traffic_lights_inset()` API
- Studied Apple Silicon unified memory architecture implications for status bar display
- Verified Metal/MPS GPU naming conventions for footer display

**Findings:**

Applied across rounds:
- "Unified Memory" display for Apple Silicon instead of separate VRAM/RAM (R1)
- Dynamic backend availability from hardware profile — not hardcoded string (R2)
- `trafficLightPosition` JSON config reference added (R2)
- Traffic light overlap on IconRail identified and fixed (R5 — contributed to the Critical)
- Platform detection via `@tauri-apps/plugin-os` for macOS body class (R5)

### Accessibility Specialist

**Research context:**
- Reviewed W3C APG Select-Only Combobox pattern and known VoiceOver/Safari bugs with `aria-activedescendant`
- Studied WCAG 2.4.7/2.4.11 focus indicator requirements for dark themes
- Researched `prefers-reduced-motion` best practices for pulse animations and micro-interactions
- Reviewed WCAG 2.5.8 minimum target size requirements for informational vs interactive footers

**Findings:**

Applied across rounds:
- `prefers-reduced-motion` on pulse badge animation (R2)
- VoiceOver/Safari known issue note for `aria-activedescendant` with roving tabindex fallback (R2)
- Footer `|` separators wrapped in `aria-hidden="true"` (R2)
- `:focus-visible` double-ring indicator system meeting 3:1 contrast ratio (R3)
- Focus restoration to trigger button on dropdown close (R3)
- `prefers-reduced-motion` on pill slide animation and dropdown open/close (R4)
- `aria-current="page"` on active IconRail button (R1)
- `<Icon>` component defaults to `aria-hidden="true"` for decorative icons (R3)
- 28px footer explicitly informational-only to avoid WCAG 2.5.8 touch target requirements (R3)
- CJK locale `--font-xs` clamping note added (R5)

---

## Consensus

The panel reached consensus after 5 rounds. The spec is comprehensive, well-structured, and implementation-ready. The most impactful finding across all rounds was the **traffic light / IconRail overlap** (Round 5) — this was a layout-breaking issue that would have surfaced late in implementation.

**Remaining conditions for PASS:**
1. All testing checklist items (now 34 items) must be verified during implementation
2. VoiceOver + Safari testing for the model dropdown is mandatory before shipping — `aria-activedescendant` may require a roving tabindex fallback
3. The `available_backends` field needs a corresponding backend API change (not just frontend)

---

## What Changed Along the Way

The major issues addressed during the 5-round review cycle:

1. **Traffic light layout (R5):** Corrected which component receives macOS traffic light padding — IconRail, not TopBar. Added platform detection via Tauri OS plugin and `app--macos` body class pattern.

2. **Accessibility completeness (R1-R4):** Added `aria-current="page"`, comprehensive ARIA combobox pattern with VoiceOver fallback notes, `:focus-visible` double-ring focus indicators, `aria-hidden` on decorative elements, `prefers-reduced-motion` on all 3 animation types, and footer separator screen reader handling.

3. **Design token system (R2-R5):** Renamed `--surface`/`--surface-2` to `--bg-surface`/`--bg-surface-2` for naming consistency, centralized z-index as token variables, added `--shadow-up/down` directional variants, added `--radius-sm/md/lg/full` tokens, and resolved the `0.7rem` ambiguity between `--font-xs` and `--font-sm` buckets.

4. **Implementation robustness (R2-R4):** Fixed `useEffect` cleanup bug in click-outside handler, replaced magic `52px` indicator multiplier with DOM-measured `offsetTop`, specified multi-path SVG icon support, added dropdown empty state, hover vs keyboard-highlight distinction, focus restoration, and close animation.

5. **Tauri 2 specifics (R2-R5):** Added `trafficLightPosition` config, corrected `data-tauri-drag-region` explanation (non-inherited, not event propagation), warned against combining with `-webkit-app-region: drag` (Windows right-click bug), and added `titleBarStyle` casing consistency.

The spec grew from ~471 lines (post-Round 1) to ~615 lines, with the increase entirely from precision additions (code examples, ARIA patterns, platform-specific notes, testing items) rather than scope creep.
