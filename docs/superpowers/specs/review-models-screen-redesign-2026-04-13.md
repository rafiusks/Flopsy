# Review Panel — Models Screen Redesign

**Date:** 2026-04-13
**Artifact:** docs/superpowers/specs/2026-04-13-models-screen-redesign-design.md
**Panel:** Frontend Developer, End-User Advocate, AI Enthusiast
**Review mode:** Deep review loop, 5 rounds
**Rounds executed:** 5

## Loop progression

| Round | Verdict               | Critical | Major | Minor | Suggestion |
|-------|-----------------------|----------|-------|-------|------------|
| 1     | BLOCK                 | 1        | 3     | 4     | 1          |
| 2     | REVISE AND RESUBMIT   | 0        | 3     | 3     | 1          |
| 3     | REVISE AND RESUBMIT   | 0        | 2     | 3     | 0          |
| 4     | PASS WITH CONDITIONS  | 0        | 1     | 2     | 2          |
| 5     | PASS                  | 0        | 0     | 1     | 2          |

## Final review (Round 5)

### Frontend Developer

**Research context:**
- W3C APG and a11y-collective both stress: page-takeover detail views need Escape-to-dismiss and focus restoration to the originating element, or keyboard users get stranded.
- Chromium's `focusgroup` attribute is shipping in 2026 but isn't yet webview-safe — manual focus management is still the right call for now.
- React `useMemo([merged, activeFilters])` single-pass facet counting is the standard pattern and is already correctly specified after Round 4.
- `AbortController` in effect cleanup is now idiomatic for cancelling parallel fetches — already specified after Round 4.

**Findings:**

🟡 **Minor — Escape key + focus restoration on Model Card**
The page takeover has a Back button but no keyboard dismiss, and the spec never says where focus lands when the card opens or where it returns on close. Spec should specify Escape-to-close and focus-restore-to-originating-card, matching Gallery detail behavior.

🔵 **Suggestion — Focus on Back button on open**
When the card mounts, autofocusing the Back button gives keyboard users an immediate exit and satisfies APG focus-management guidance.

### End-User Advocate

**Research context:**
- Civitai's own browser UX has converged on: facet counts inline on sidebar, relative timestamps, copy-on-click trigger words, partial-failure warning chips. The spec now matches all four.
- Empty-state + reset-filters pattern is covered.
- Keyboard shortcut scoping (ignore text inputs) is a known gotcha that's already addressed.

**Findings:**

No significant findings — reviewed IA (Library/Discover tab split), friction (per-group sort default, lazy thumbnails, relative timestamps), empty states (zero-installed CTA, reset-filters, Civitai region-block chip), and accessibility (shortcut input-scoping, focus management). All internally consistent.

### AI Enthusiast

**Research context:**
- Civitai's 2026 base-model taxonomy is: SD 1.5, SD 2.1, SDXL, Pony, Illustrious, NoobAI (v-pred), SD3, FLUX.1, Z-Image, plus assorted tails. The spec's current enum covers all the volume ones.
- NoobAI v-pred vs Illustrious epsilon LoRA incompatibility is real and widely documented — the spec correctly splits them.
- HF `trendingScore` sort is the right choice for the `list_popular` helper; all-time downloads would return a fossilized SD1.5-era list.
- Civitai `nsfw=false` alone under-filters (known API bug); the spec correctly pairs it with an `nsfwLevel` ceiling.
- Single-file safetensors from Civitai are the majority of SDXL content users want; the spec correctly keeps them.

**Findings:**

🔵 **Suggestion — "Fits my hardware" compatibility dot definition**
Discover cards carry a compatibility dot but the spec didn't define it until this round. The definition (green/yellow/red by `size_mb` vs VRAM, reusing `compatibilityColor` from `formatting.ts`) is now in place.

## Consensus & verdict

**Final verdict: PASS**

The spec now reads as a complete, implementation-ready design. Every load-bearing concern has a concrete answer: extended backend response schemas with exact field lists; a structured metadata block sourced from the existing payload so the card fills immediately; Tauri CSP adjustments enumerated with specific hosts; rehype-sanitize paired with react-markdown behind a lazy-loaded wrapper; abortable parallel fetches; scoped keyboard shortcuts with Escape dismissal and focus restoration; a nine-value architecture enum that actually reflects Civitai's taxonomy; a passive staleness valve for the Featured registry; and partial-failure warning chips that reuse `sources_status`. Remaining findings are a single Minor (already applied) and two Suggestions (also applied), well below the PASS WITH CONDITIONS threshold.

Conditions: none.

## What changed along the way

The spec entered the loop as a solid top-level plan but shallow in three places that broke when looked at seriously. First, the Model Card had no way to surface trigger words, license, model type, or base-model lineage — the AI Enthusiast pushed hard on this, which dragged `RemoteModelInfo` into an extension with five new fields and added a `ModelCardMetadata` component that renders synchronously from the existing payload instead of waiting for README. Second, the "popular models" plumbing was naive — sort was all-time HF downloads, single-file safetensors were going to get filtered out, Civitai NSFW filtering was under-specified, and the architecture enum merged Pony/Illustrious/NoobAI into plain "sdxl" even though their LoRAs aren't interchangeable; the loop fixed all four and added a passive deprecation signal to Featured. Third, the XSS and webview-integration surface around `react-markdown` was ignored — `rehype-sanitize` was added with a conservative schema, a lazy-loaded wrapper keeps ~60KB out of the grid bundle, and the Tauri CSP got explicit `img-src` and `connect-src` entries so README images and the gallery carousel actually render. Smaller but load-bearing adjustments followed: download polling gated on visibility and in-flight state, facet counts memoized in a single pass, abortable parallel fetches, keyboard shortcuts scoped to the Models screen and input-aware, Escape-to-close with focus restoration, and relative timestamps on Library cards. The spec ended meaningfully tighter than it entered without gaining non-goals.
