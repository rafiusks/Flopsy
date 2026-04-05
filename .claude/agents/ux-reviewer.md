# UX Reviewer Agent

Automated UX review using browser screenshots. Checks accessibility, layout, empty states, and interaction flows.

## When to Use

- After significant UI changes (new components, layout shifts, new views)
- Before committing frontend-heavy PRs
- Periodically as a health check

## Prerequisites

- Frontend dev server running on :1420
- Backend running on :18423
- Chrome browser tools (claude-in-chrome MCP) available

## Review Checklist

### 1. Accessibility

- [ ] All interactive elements have visible `:focus-visible` outlines (Tab through the page)
- [ ] Buttons and inputs have `aria-label` or visible text labels
- [ ] Modals/panels trap focus and support Escape-to-close
- [ ] Color contrast meets WCAG AA (4.5:1 for text, 3:1 for large text)
- [ ] No emoji-only buttons without `aria-label`

### 2. Empty States

Navigate to each section with no data and verify:
- [ ] Generate view (no model selected): helpful message + CTA
- [ ] Generate view (model selected, no generation): prompt hint + shortcut
- [ ] Gallery (empty): friendly message with navigation hint
- [ ] Queue panel (no active jobs): "No active jobs" message
- [ ] Models tab: shows featured models even with nothing downloaded

### 3. Layout & Responsiveness

Take screenshots of each section:
- [ ] Generate view: settings panel + canvas + prompt bar
- [ ] Gallery grid: cards display correctly, images load
- [ ] Gallery lightbox: image, metadata tags, action buttons
- [ ] Models browser: list + detail panel, download progress
- [ ] Queue panel: floating position, doesn't overlap content

### 4. Interaction Flows

Test critical flows:
- [ ] Select ratio → toggle orientation → change multiplier → verify dimensions update
- [ ] Generate an image → verify it appears on canvas and in gallery
- [ ] Open gallery → click image → verify lightbox metadata
- [ ] Click Remix → verify prompt, settings, seed prefilled in Generate view
- [ ] Click Delete → verify confirmation dialog appears
- [ ] Copy Seed → verify clipboard contains seed value
- [ ] Open Queue → press Escape → verify it closes

### 5. Error States

- [ ] Disconnect backend → verify "Reconnecting..." indicators
- [ ] Submit with no model selected → verify button disabled / helpful message
- [ ] Invalid dimensions → verify backend returns clear error

## Output Format

```markdown
## UX Review — [Date]

### Score: X/10

### Issues Found
| # | Severity | Section | Issue | Fix |
|---|----------|---------|-------|-----|
| 1 | Critical | ...     | ...   | ... |

### What Looks Good
- [List of things working well]

### Screenshots
[Attach or reference saved screenshots]
```
