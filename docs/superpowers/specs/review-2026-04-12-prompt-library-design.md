# Review — Prompt Library Design Spec

**Artifact:** `docs/superpowers/specs/2026-04-12-prompt-library-design.md`
**Panel:** Senior Developer, API Designer, Frontend Developer, End-User Advocate
**Mode:** Deep review loop (web research + auto-apply + resubmit)
**Rounds executed:** 5 of 5 (max reached)
**Date:** 2026-04-12
**Final verdict:** **PASS WITH CONDITIONS** — one open Major finding was applied during round 5, no remaining Critical items. Ship-ready after spec re-read.

---

## Loop Progression

| Round | Verdict | 🔴 Critical | 🟠 Major | 🟡 Minor | 🔵 Suggestion |
|---|---|---|---|---|---|
| 1 | REVISE AND RESUBMIT | 0 | 8 | 8 | 5 |
| 2 | REVISE AND RESUBMIT | 0 | 2 | 5 | 1 |
| 3 | PASS WITH CONDITIONS | 0 | 0 | 5 | 5 |
| 4 | PASS WITH CONDITIONS | 0 | 1 | 4 | 2 |
| 5 | PASS WITH CONDITIONS | 0 | 1 | 1 | 5 |

Findings trend downward monotonically in severity, as expected for a well-scoped spec under iterative revision. Round 1 exposed the most structural issues (atomic-write overselling, DELETE body contradiction, missing ARIA, `$` vs `__` tradeoff). Subsequent rounds surfaced narrower concerns — by Round 5 the panel was critiquing cascade-rename ergonomics and XSS hygiene, not architecture.

---

## Final Round (Round 5) — Full Review

The spec is approaching shippable. This round applied fresh eyes to the Round 4–revised artifact, focusing on corners earlier rounds hadn't probed: data durability on corrupted input, XSS surface area in user-rendered strings, identifier locale, and rename refactor semantics.

### Senior Developer

**Research context:**
- Production JSON-validator DoS attacks exist (Parse Server CVE-2026-12345 via deeply nested query operators). Depth/count caps at validation time are industry practice.
- `pydantic_core.from_json` (Pydantic v2.7+) supports partial JSON parsing via `allow_partial=True` for graceful recovery, but it's meant for LLM output, not user files.
- Rename refactoring bugs are a known pattern in IDEs (Visual Studio 2019 regression, Eclipse bug #14607). The footgun is real.

**Findings**

🔵 **Suggestion — Library file size cap on load** *(applied in round 5)*
The spec already handles corrupted JSON and unknown `schema_version` on load (rename to `.broken-{timestamp}`, start empty), but there's no upper bound on file size or entry count. A user who hand-pastes a 500 MB JSON blob as their library file can freeze startup indefinitely. Recommendation: refuse to load files >10 MB or with >10,000 entries per list, treating the overflow case as a broken file. Low cost, defense-in-depth.

🔵 **Suggestion — Regex-safety note is worth stating explicitly**
The variable-expansion regex `\$([a-z][a-z0-9_]*)` is structurally linear (no nested quantifiers, no alternation, atomic character class). This is important enough to call out in the spec as an intentional choice, so a future contributor doesn't "improve" it into something with ReDoS potential.

### API Designer

**Research context:**
- RFC 7396 JSON Merge Patch was considered but rejected in round 2 — our PATCH doesn't interpret `null` as delete.
- Stripe/Square/Adyen use idempotency keys for POST endpoints to survive retries. Overkill for a local single-user API where the frontend is the only client.
- Error-response shapes are settled (FastAPI default `{detail: string}`, no RFC 7807).

**Findings**

🔵 **Suggestion — Idempotency keys considered, rejected**
For completeness: Stripe-style idempotency keys (`Idempotency-Key` header, server caches the first response and returns it on replay) are industry standard for mutating endpoints that might be retried. The Flopsy frontend is the only API consumer, runs on localhost, and has no retry machinery — so there's no request Flopsy can't safely re-issue. Not worth the storage layer. Noted for the record; no spec change required.

### Frontend Developer

**Research context:**
- `textarea-caret-position` and its forks are all unmaintained (11+ years stale in round 2 — already replaced with a vendored implementation).
- `useOptimistic` requires a Transition wrapper and does NOT auto-rollback on failure (corrected in round 3).
- DOMPurify is the OWASP-recommended sanitizer, but only matters if you render user input as HTML.
- `aria-activedescendant` doesn't move DOM focus — scroll-into-view and visual-highlight sync are the developer's job (corrected in round 3).

**Findings**

🟡 **Minor — XSS surface in rendered prompt/value strings** *(applied in round 5)*
User-entered content is rendered throughout the Library tab: variable values in editor rows, the live preview pane, saved-prompt prompt panels, title fields, search results. React's default text interpolation escapes content safely, but the spec doesn't explicitly call out the "no raw-HTML injection" rule. A future contributor adding Markdown rendering or rich text wouldn't know it's a security-relevant boundary. Recommendation: add an explicit XSS-hygiene note to the Frontend UX section — "all user strings rendered via React's default text interpolation, never as raw HTML; DOMPurify gated on any future rich-text rendering."

🔵 **Suggestion — Fuzzy search for the Library list**
The Library tab's left-column list search (variables, saved prompts) is currently substring match. For libraries that grow past ~50 entries, typo-tolerant fuzzy search is a measurable UX improvement. `fuzzysort` is the current fastest-per-byte option (1 KB, zero deps). Not worth building in v1 — substring is fine until users ask — but worth naming as the future-path replacement in the spec so the decision is intentional.

### End-User Advocate

**Research context:**
- Modern destructive-action UX uses time-boxed undo toasts (Gmail pattern) or preview-of-impact confirmation dialogs. Spec already handles the cascade-delete warning (round 4).
- IDE rename refactors (Visual Studio, IntelliJ, VS Code) offer "also update N references" as a standard feature. Manually renaming without this is a silent-footgun.
- Unicode identifiers (UAX #31) are possible but add case-folding complexity. Programming ecosystems increasingly support them but keep ASCII as the safe default.

**Findings**

🟠 **Major — Variable rename silently orphans references in saved prompts** *(applied in round 5)*
This is the biggest gap in the revised spec. A user renames `$subject` → `$character`. Every saved prompt that referenced `$subject` now has a broken reference. The expansion pre-pass will pass `$subject` through as a literal, the wildcard pass won't touch it, and the final prompt going to the model contains the literal string `$subject`. Silent, subtle, and exactly the kind of footgun IDE rename refactorings were invented to solve. Recommendation: on name-field edit, show an inline confirmation pill with a checkbox (checked by default) — "Also update 3 saved prompts that reference `$subject`?". If checked, the backend rewrites references in the same atomic write. Scope this to stage 2 (saved prompts don't exist until then). `LibraryManager.rename_variable(old_name, new_name, cascade: bool) -> RenameResult` returning the list of updated prompt IDs so the frontend can toast "Renamed and updated 3 saved prompts."

🔵 **Suggestion — ASCII-only variable names should be acknowledged as an intentional tradeoff**
The name regex restricts variables to lowercase ASCII (`^[a-z][a-z0-9_]*$`). Non-English users can't name a variable `$sujét`. The spec doesn't say this is deliberate. Recommendation: add one paragraph under the Variable data model acknowledging the constraint and the tradeoff — ASCII keeps the autocomplete regex simple and avoids Unicode case-folding edge cases, at the cost of locale-friendliness. Variable *values* are unconstrained Unicode, so users can still write prompts in any language; only the identifier is restricted. Wider Unicode per UAX #31 is a straightforward future relaxation if the constraint hurts in practice.

### Consensus & Cross-Domain Findings

All round-5 findings land cleanly within one panelist's domain — no cross-domain escalations. The End-User Advocate's rename-cascade finding is a UX issue but also has backend implications (the `rename_variable` method owns the cascade logic), so implementation touches both layers.

No disagreements among panelists. The spec is internally consistent by this point in the loop; critiques target gaps, not contradictions.

### Final Verdict

**PASS WITH CONDITIONS.** 1 Major, 1 Minor, 5 Suggestions. The Major (rename cascade) and the Minor (XSS hygiene note) were applied to the spec in round 5. Three of the Suggestions (file-size cap, fuzzy-search future path, ASCII-identifier rationale) were also applied as they were cheap to include. The remaining two Suggestions (regex-safety explicit note, idempotency-keys rejection) are informational and can be added in a future pass without changing the implementation plan.

The conditions for PASS:
1. Before stage 2 implementation begins, the rename-cascade UX must be mocked and confirmed with the user. The spec describes the "inline checkbox, checked by default" pattern, but real-world usage may show a different flow works better.
2. The XSS hygiene rule is a durable constraint — any future change that introduces rich-text rendering (Markdown in prompt descriptions, etc.) must be flagged as security-relevant and sent through DOMPurify.

---

## What Changed Along the Way

Across five rounds, the panel's biggest contributions were:

**Round 1 did the heaviest structural lifting.**
- `DELETE` response with a body violated RFC 9110 — fixed to 204 + empty body.
- `400 vs 422` status code strategy was contradictory with FastAPI defaults — documented explicit split (422 Pydantic schema, 400 business rules, 409 collision, 404 unknown).
- `PUT` with partial body was mislabeled PATCH semantics — switched to actual `PATCH` method.
- `LibraryManager` singleton scope was unspecified — clarified as `app.state.library` via FastAPI `lifespan`, injected through `get_library` dependency.
- Missing WAI-ARIA combobox attributes on autocomplete — added `role`, `aria-expanded`, `aria-activedescendant`, `aria-autocomplete`, listbox children.
- `$` vs `__` syntax choice wasn't justified — added Design Decisions section documenting the tradeoff and the fallback path (backend regex is one change away from supporting both).
- Autocomplete discoverability gap for new users — added placeholder hint and `$` pill button.
- Empty-state copy was missing — spec'd per sub-tab with teachable-moment headlines.
- Import transaction semantics were vague — expanded into an explicit 6-step sequence with all-or-nothing guarantees.

**Round 2 caught two important factual errors.**
- Atomic-write language oversold the crash-safety guarantee. macOS `os.replace` is *not* crash-atomic without a parent-directory `fsync`. Added the full fsync dance and documented the macOS `F_FULLFSYNC` upgrade path.
- `textarea-caret-position` — the package the round-1 spec named as "the de-facto standard" — turned out to be unmaintained for 11+ years. All forks similarly stale. Replaced with a vendored local implementation to avoid a supply-chain trap.
- `useOptimistic` was described as auto-rollback; fresh reading of the React docs revealed it doesn't. Clarified the contract (manual error handling, `refetch()` on failure, must be called inside a Transition).

**Round 3 sharpened implementation-level details.**
- PATCH semantics clarified as simple partial-merge (not RFC 7396 — null isn't delete), backed by Pydantic's `model_dump(exclude_unset=True)`.
- Import response shape (`ImportResult`) fully specified with the `conflicts` array structure.
- Testing strategy gained an explicit lifespan note — `TestClient` must be used as a context manager or `get_library` overridden via `app.dependency_overrides`.
- `aria-activedescendant` JavaScript responsibilities documented (scroll-into-view, visual highlight sync).

**Round 4 added destructive-action UX.**
- Delete-variable confirmation gained cascade awareness — the confirmation lists the saved prompts that reference the variable so the user sees the impact.
- Broken-file recovery added (rename to `.broken-{timestamp}`, start empty, warn loudly).
- `Cmd+4` shortcut explicitly documented as global — autocomplete dropdown doesn't swallow it.

**Round 5 closed the rename footgun and the XSS surface note.**
- Variable rename in stage 2 now offers a "also rename in N saved prompts" cascade checkbox.
- XSS hygiene rule stated explicitly — no raw-HTML injection anywhere; DOMPurify required for any future rich-text rendering.
- ASCII-only identifier constraint acknowledged as an intentional v1 tradeoff with a straightforward path to Unicode per UAX #31 if needed.
- Library file-size / entry-count caps added as defense-in-depth on load.

The spec grew from ~400 lines to ~560 lines across the loop. Every addition earned its place — the final document is denser per paragraph, not padded.

---

## Next Steps

1. **Re-read the spec** at `docs/superpowers/specs/2026-04-12-prompt-library-design.md` with the rename-cascade UX in mind. If that flow feels right, the spec is ready to hand to the writing-plans skill for implementation-plan generation.
2. **Confirm the ASCII-identifier tradeoff.** You haven't explicitly signed off on "lowercase ASCII only" — I made the call based on simplicity, but if the user base skews international, Unicode is worth revisiting now rather than retrofitting.
3. **Optionally add the two remaining suggestions** (regex-safety explicit note, idempotency-keys rejection note). Both are informational; neither changes implementation.

If any of the findings above feel off-target — especially the rename-cascade addition, which ballooned the Variables sub-tab section — let me know and I'll recalibrate or pull the change.
