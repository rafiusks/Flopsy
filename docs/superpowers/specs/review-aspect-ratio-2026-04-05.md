# Review: Aspect Ratio Presets Build Spec

**Panel:** Senior Developer, Performance Engineer, Apple Silicon Engineer
**Review mode:** Deep review loop (5 rounds)
**Date:** 2026-04-05
**Artifact:** `2026-04-05-aspect-ratio-presets.md`

This review covers the aspect ratio selector: ratio computation, UI components, CSS theming, orientation toggle, and integration with Flopsy's existing settings flow.

---

## Loop Progression

| Round | Verdict | Critical | Major | Minor | Suggestion |
|-------|---------|----------|-------|-------|------------|
| 1 | REVISE AND RESUBMIT | 0 | 0 | 1 | 0 |
| 2 | REVISE AND RESUBMIT | 0 | 0 | 2 | 0 |
| 3 | REVISE AND RESUBMIT | 0 | 1 | 0 | 0 |
| 4 | PASS | 0 | 0 | 0 | 0 |
| 5 | **PASS** | 0 | 0 | 1 | 0 |

---

## Final Review (Round 5)

### Senior Developer

**Research context:**
- Verified `Math.round()` in JavaScript rounds half-up (unlike Python's banker's rounding). `Math.round(0.5) = 1`, so `snapTo8(4) = 8`, not 0. The `Math.max(8, ...)` guard handles the degenerate `snapTo8(0) = 0` case.
- Confirmed all pre-computed dimension values against the formula. All 16 cells in the dimension table (4 ratios × 2 orientations × 2 arch groups) are correct and are multiples of 8 within arch limits.
- The `computeDimensions` clamping logic is sequentially safe: clamping width to max and recomputing height cannot produce a second dimension exceeding max, because the max is always ≥ the base, and the area-preserving formula constrains the product.
- React state with `selectedRatio: string | null` is clean — no stale closure risk with React 19's batched updates.

**Findings:** None remaining. The spec is clean, focused, and correctly scoped as frontend-only.

### Performance Engineer

**Research context:**
- The `computeDimensions` function performs 2 square roots, 2 divisions, and 2 rounding operations. This executes in microseconds — no performance concern even on rapid ratio switching.
- No network calls, no backend roundtrips. All computation is local.
- CSS transitions are limited to `border-color` and `background-color` (0.15s) — lightweight, no layout thrash.

**Findings:** None. This is an inherently lightweight feature — pure local computation and UI updates.

### Apple Silicon Engineer

**Research context:**
- Confirmed that all diffusion architectures supported by Flopsy (SD 1.5, SDXL, SD3, FLUX) require dimensions as multiples of 8. The VAE spatial compression ratio is 8:1 for all of these. No architecture requires 64-alignment.
- The area-preserving strategy (target area = base²) produces dimensions close to each model's training resolution budget, which is optimal for generation quality on Apple Silicon (avoids wasting unified memory on oversize latents).
- FLUX models sometimes use non-square defaults (e.g., schnell at 512×512 despite native 1024). The spec handles this correctly — `selectedRatio` is matched to model defaults on mount, not hardcoded.

**Findings:** None. The spec correctly delegates all GPU concerns to the existing engine — the aspect ratio selector only controls the dimensions passed to generation.

---

## Consensus

All three panelists agree: the aspect ratio presets spec is ready to build. The feature is well-scoped (frontend-only, no backend changes), the math is verified, and the interaction design is clean. The area-preserving computation strategy is the right choice — it maintains each model's trained pixel budget while giving users intuitive ratio control.

**Verdict: PASS**

---

## What Changed Along the Way

### Round 1 Fixes

1. **`snapTo8` can return 0 (Minor).** `snapTo8(0)` returns 0, which is an invalid dimension. While `computeDimensions` shouldn't produce values near 0 for any reasonable ratio, a defensive `Math.max(8, ...)` guard prevents edge-case bugs. Fixed: `return Math.max(8, Math.round(value / 8) * 8)`.

### Round 2 Fixes

2. **Portrait preference lost through 1:1 transition (Minor).** When going portrait → 1:1 (square) → non-square ratio, the user's previous portrait preference is lost because 1:1 overwrites orientation to "square" and the handler defaults back to landscape. Documented as a Known Limitation with a suggested fix (store last non-square orientation separately).

3. **`ARCH_BASE`/`ARCH_MAX` duplicate backend constants (Minor).** The frontend hardcodes resolution limits that are already defined in `engine.py`. If the backend changes, the frontend must be updated manually. Documented as a Known Limitation with a suggested API endpoint for future improvement.

### Round 3 Fixes

4. **CSS uses nonexistent theme variables (Major).** The spec's CSS referenced `--accent-bg`, `--border-secondary`, `--border-primary`, and `--text-tertiary` — none of which exist in Flopsy's `styles.css`. These would cause unstyled or invisible elements. Fixed to use the actual theme variables: `--accent-subtle`, `--border`, `--border-subtle`, and `--text-muted`.

### Round 4

No findings. All CSS variables verified, dimension table confirmed, interaction flow validated.

### Round 5 Fixes

5. **Scope line and wireframe inconsistent with design (Minor).** The scope description listed "9:16" and "2:3" as separate ratios, and the wireframe showed a "9:16" button — but the actual design uses 4 landscape-first ratios with an orientation toggle. Fixed scope line and wireframe to match the implementation.
