# Review: LLM Chat via llama.cpp Design Spec

**Panel:** Senior Developer, Security Expert, API Designer, Performance Engineer, End-User Advocate, DevOps Engineer, r/LocalLLaMA Power User
**Mode:** Deep review loop (web research + auto-apply + resubmit)
**Rounds:** 5
**Date:** 2026-04-16
**Artifact:** `docs/superpowers/specs/2026-04-16-llm-chat-design.md`

## Loop Progression

| Round | Verdict | Critical | Major | Minor | Suggestion |
|-------|---------|----------|-------|-------|------------|
| 1 | REVISE AND RESUBMIT | 1 | 7 | 10 | 5 |
| 2 | PASS WITH CONDITIONS | 0 | 0 | 7 | 8 |
| 3 | PASS WITH CONDITIONS | 0 | 0 | 4 | 7 |
| 4 | PASS | 0 | 0 | 0 | 4 |
| 5 | PASS | 0 | 0 | 0 | 1 |

## Final Review (Round 5)

### Senior Developer

**Research context:**
- llama-server router mode supports dynamic model load/unload without process restart (shipped 2025)
- `--models-dir` auto-discovers GGUFs, `--models-max` controls LRU eviction
- `--sleep-idle-seconds` for auto-idle unload
- Default 4 parallel slots split context; `--parallel 1` for single-user is correct

No significant findings. Spec correctly uses router mode, subprocess monitoring via asyncio (not polling), context window sizing is conservative and documented, GPU sharing has concrete unload-before-gen behavior. Architecture is clean: single process manages both the Python inference engine and llama-server, single API surface for frontend.

### Security Expert

**Research context:**
- 175,000 Ollama servers found exposed via 0.0.0.0 binding (SecurityBoulevard, March 2026)
- llama-server `/health` endpoint is public by default (no auth)
- Model extraction attacks documented on exposed LLM servers

No significant findings. Spec binds to 127.0.0.1 (correct), uses random API key via `secrets.token_urlsafe(32)` stored in memory only (good), sanitizes model filenames and LLM markdown output. The `/health` endpoint being public on localhost is acceptable for a desktop app.

### API Designer

**Research context:**
- llama-server's OpenAI-compatible API uses SSE for streaming `/v1/chat/completions`
- Router mode provides `/models`, `/models/load`, `/models/unload`
- Anthropic Messages API also supported (`/v1/messages`)

No significant findings. Endpoints align with llama-server's native API naming. The SSE→WebSocket proxy is justified by consistency with existing Flopsy WebSocket patterns. Error format defined. Load endpoint correctly returns "loading" immediately with polling pattern. Status endpoint semantics (health vs loaded_model) are clear.

🔵 **Suggestion:** The `GET /api/models/gguf-files` endpoint breaks the `/api/chat/` prefix pattern. Consider `/api/chat/gguf-files` for consistency, or keep under `/api/models/` if shared with the Models screen for GGUF browsing.

### Performance Engineer

**Research context:**
- Apple Silicon: 60-120 tok/s for 7B models, ~75% RAM usable by GPU (Metal limitation)
- Q4_K_M 7B: ~4-5GB model weights + ~1GB KV cache at 4K context
- Running concurrent GPU workloads doesn't improve throughput — they share bandwidth
- MLX ~50% faster than llama.cpp on Apple Silicon for short context

No significant findings. Context window at 4096 is conservative and correct for 16GB Macs. GPU unload-before-image-gen with verified completion prevents OOM. `--models-max 1` prevents accidental concurrent model loads. Memory math is documented.

### End-User Advocate

No significant findings. All three onboarding states covered (no binary, no models, has models). Loading UX has spinner with model name and 1s polling. Error messages are user-friendly with actionable suggestions. Cancel protocol defined. Context overflow shows clear message.

🔵 **Suggestion:** Persist `selectedModel` in localStorage (like image model selection) so user doesn't re-select on every app launch.

🔵 **Suggestion:** Add a "Clear chat" button in the top bar alongside model selector and unload. Without it, users must navigate away and back to reset conversation.

### DevOps Engineer

**Research context:**
- llama-server `/health` returns 200 `{"status": "ok"}` or 503 during loading
- Sidecar binaries need arch-specific suffixes (aarch64-apple-darwin)
- Health requests may queue under load — important for status polling

No significant findings. Binary detection uses `shutil.which()` (correct, covers full PATH). Homebrew fallback explicit. Subprocess monitoring via asyncio pipes and process watcher (no polling). SIGTERM → SIGKILL shutdown sequence is proper. Log integration with existing Backend Console via `[llama]` module tag.

### r/LocalLLaMA Power User

**Research context:**
- Q4_K_M is community consensus "safe default" for quality/speed
- Ollama wraps llama.cpp, "just works", 55 tok/s on 8B
- GGUF is THE standard format, `--models-dir` is the modern approach
- Top GGUF publishers: bartowski, unsloth, ggml-org (not just TheBloke)

No significant findings. Spec correctly supports any HF GGUF repo (not locked to specific publishers). Q4_K_M tagged as recommended. External GGUF import via filesystem documented. Ollama and MLX noted as future backend options — the proxy architecture makes this trivial.

## Verdict: PASS

All Critical, Major, and Minor issues resolved across 5 rounds. Remaining items are low-priority Suggestions that can be addressed during implementation.

## What Changed Along the Way

The major issues addressed during the review cycle were:

1. **Router mode adoption** (Round 1, Critical) — Original spec used single-model mode with process restart per model switch. Replaced with llama-server's router mode: start once, load/unload models dynamically via API. Eliminated fragile port-rebinding race conditions.

2. **Concrete GPU sharing behavior** (Round 1, Major) — Changed from vague "warn user" to explicit protocol: unload chat model → verify unloaded → start image gen. Prevents OOM on 16GB Macs.

3. **Context window sizing** (Round 1, Major) — Added `-c 4096` default (was unspecified). Documented memory implications: ~1GB KV cache for 7B model. Noted conversation length limit (~3K words).

4. **Model loading UX** (Round 1, Major) — Added loading spinner, 1s polling interval, error messages with actionable suggestions, and three distinct onboarding states.

5. **Binary detection and install guidance** (Round 1, Major) — Changed from "expect on PATH" to `shutil.which()` + Homebrew fallback + clear install instructions in Chat tab.

6. **Subprocess monitoring** (Rounds 1-2) — Replaced process polling with asyncio pipes and process watcher. Added log stream integration for Backend Console.

7. **API contract clarity** (Rounds 2-3) — Defined error response format, clarified health vs loaded_model semantics, specified load endpoint returns "loading" immediately, added filesystem fallback when server isn't running.

8. **Security hardening** (Rounds 1-2) — Added `--api-key` with `secrets.token_urlsafe(32)`, markdown sanitization for LLM output, filename sanitization, memory-only key storage.

## Remaining Suggestions (for implementation)

1. `/api/models/gguf-files` endpoint naming — consider `/api/chat/gguf-files` for prefix consistency
2. Persist `selectedModel` in localStorage across app restarts
3. Add "Clear chat" button in top bar
4. llama-server log verbosity flag for cleaner Backend Console output
5. Display name mapping for GGUF filenames (e.g., "llama-3.2-3b.Q4_K_M.gguf" → "Llama 3.2 3B (Q4_K_M)")

## Research Sources

- [llama.cpp Server README](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md)
- [llama.cpp Model Management (Router Mode)](https://huggingface.co/blog/ggml-org/model-management-in-llamacpp)
- [Exposed Ollama Servers: Security Risks](https://securityboulevard.com/2026/03/exposed-ollama-servers-security-risks-of-publicly-accessible-llm-infrastructure/)
- [llama.cpp Performance on Apple Silicon](https://github.com/ggml-org/llama.cpp/discussions/4167)
- [Apple Silicon Limitations with Local LLMs](https://stencel.io/posts/apple-silicon-limitations-with-usage-on-local-llm%20.html)
- [Practical GGUF Quantization Guide for iPhone and Mac](https://enclaveai.app/blog/2025/11/12/practical-quantization-guide-iphone-mac-gguf/)
- [LM Studio Setup and Usage Guide](https://mljourney.com/lm-studio-complete-setup-and-usage-guide/)
- [llama.cpp Health Check Endpoint](https://github.com/ggml-org/llama.cpp/issues/4746)
- [Building Local LM Desktop Applications with Tauri](https://medium.com/@dillon.desilva/building-local-lm-desktop-applications-with-tauri-f54c628b13d9)
- [Comparative Study: MLX, MLC-LLM, Ollama, llama.cpp](https://arxiv.org/pdf/2511.05502)
