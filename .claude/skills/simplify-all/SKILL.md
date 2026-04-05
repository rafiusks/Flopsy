---
name: simplify-all
description: Review the entire codebase for code reuse, quality, and efficiency issues. Unlike /simplify which reviews only changed files, this scans all source files.
disable-model-invocation: true
---

# Simplify All

Full-codebase review for reuse, quality, and efficiency. Use when you want to audit beyond the current diff — e.g., after a large feature lands, before a release, or periodically.

## Phase 1: Collect Source Files

Gather all source files to review:

```bash
# Frontend
find src -name '*.ts' -o -name '*.tsx' | sort

# Backend
find backend/flopsy -name '*.py' | sort
```

Read each file to build context. For large codebases, prioritize:
1. Files with the most imports/dependents (hubs)
2. Files changed most recently (`git log --format='%at %s' --diff-filter=M -- <file>`)
3. Files over 200 lines

## Phase 2: Launch Three Review Agents in Parallel

Use the Agent tool to launch all three agents concurrently in a single message. Pass each agent the full list of files and their contents (or instruct agents to read them).

### Agent 1: Code Reuse Review

Across the **entire codebase**:

1. **Find duplicated logic** — functions, patterns, or inline code that appears in multiple files and should be extracted to a shared utility.
2. **Find unused exports** — functions, types, or constants that are exported but never imported elsewhere.
3. **Find inconsistent patterns** — the same concept implemented differently in different files (e.g., error handling, API calls, state management).
4. **Find missing abstractions** — repeated 3+ line patterns that should be a shared helper.

### Agent 2: Code Quality Review

Across the **entire codebase**:

1. **Redundant state**: state that duplicates other state, cached values that could be derived
2. **Dead code**: unreachable branches, unused variables, commented-out code
3. **Inconsistent naming**: mixed conventions (camelCase vs snake_case in the same layer)
4. **Leaky abstractions**: components/modules exposing internal details
5. **Missing error handling**: unhandled promise rejections, missing try/catch at boundaries
6. **Overly complex functions**: functions doing too many things, deeply nested conditionals
7. **Unnecessary comments**: comments explaining WHAT (delete), keep only non-obvious WHY

### Agent 3: Efficiency Review

Across the **entire codebase**:

1. **Unnecessary work**: redundant computations, repeated file reads, N+1 patterns
2. **Hot-path bloat**: expensive operations on render/startup/request paths
3. **Memory leaks**: missing cleanup in effects, unbounded caches, event listener leaks
4. **Bundle size**: large imports that could be tree-shaken or lazy-loaded
5. **Unnecessary re-renders**: unstable references in props, missing memoization where it matters
6. **Backend**: blocking calls in async routes, missing connection pooling, unnecessary serialization

## Phase 3: Fix Issues

Wait for all three agents to complete. Aggregate findings, deduplicate, and fix each issue directly. If a finding is a false positive or genuinely not worth addressing, note it briefly and move on.

## Phase 4: Summary

List all fixes made and any findings intentionally skipped with brief justification. Run `npm run build` (frontend) and `cd backend && ruff check .` (backend) to verify no regressions.
