---
name: pre-commit-main
description: Run CLAUDE.md audit, automation recommendations, and compact before committing to main
disable-model-invocation: true
---

# Pre-Commit Main

Run this before every commit to main. Ensures the repo and Claude setup are in the best state possible.

## Steps (run in order)

### 1. CLAUDE.md Improver

Invoke the `claude-md-management:claude-md-improver` skill to audit and update CLAUDE.md files. Review the quality report and apply any suggested improvements.

### 2. Automation Recommender

Invoke the `claude-code-setup:claude-automation-recommender` skill to check if hooks, skills, agents, or MCP servers need updating based on current codebase state. Implement any approved recommendations.

### 3. Compact

After the above are done, run `/compact` to clean up the conversation context before the commit work begins.

## After completion

Proceed with the commit as normal. The CLAUDE.md, automations, and conversation context are now up to date.
