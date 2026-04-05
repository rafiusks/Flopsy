# Review: Job Queue Build Spec

**Panel:** Senior Developer, Performance Engineer, Apple Silicon Engineer
**Review mode:** Deep review loop (5 rounds)
**Date:** 2026-04-05
**Artifact:** `2026-04-05-job-queue.md`

This review covers the full spec: asyncio.PriorityQueue worker, SQLite persistence, WebSocket broadcasting, REST endpoints, legacy bridge, and React queue UI.

---

## Loop Progression

| Round | Verdict | Critical | Major | Minor | Suggestion |
|-------|---------|----------|-------|-------|------------|
| 1 | REVISE AND RESUBMIT | 0 | 2 | 1 | 0 |
| 2 | REVISE AND RESUBMIT | 0 | 1 | 2 | 0 |
| 3 | REVISE AND RESUBMIT | 0 | 0 | 3 | 0 |
| 4 | REVISE AND RESUBMIT | 0 | 1 | 2 | 1 |
| 5 | **PASS** | 0 | 0 | 2 | 1 |

---

## Final Review (Round 5)

### Senior Developer

**Research context:**
- `asyncio.create_task()` returns a `Task` object, but the event loop holds only a weak reference to it. Without a strong reference, the task can be garbage-collected before completing. This is a documented Python quirk (CPython issue #91887) and flagged by Ruff rule RUF006.
- `asyncio.PriorityQueue.put()` blocks when the queue is at maxsize. `put_nowait()` raises `asyncio.QueueFull` immediately. For a REST endpoint that needs to return quickly, `put_nowait()` with error handling is the correct choice.
- `ThreadPoolExecutor(max_workers=1)` guarantees serial execution in practice (one worker thread, FIFO task queue), though this isn't formally documented as a contract.

**Findings:** None remaining. The fire-and-forget task GC issue has been fixed with `_background_tasks` set + `add_done_callback(discard)`. Queue-full handling uses `put_nowait()` with proper rollback (remove from `_jobs`, mark failed in SQLite, raise `ValueError`). Both REST endpoint and legacy bridge catch the error. The `SubmitJobRequest` validates `type` and `priority`; per-type param validation is documented as a Known Limitation with clear rationale for deferring it.

### Performance Engineer

**Research context:**
- SQLite `PRAGMA synchronous=NORMAL` with WAL mode: fsync happens at checkpoint, not every commit. App crashes are safe (journal recovery). Power failures can lose committed transactions since the last checkpoint.
- Preview throttling at every 5th step reduces broadcast volume by ~80% for a typical 25-step generation. Base64 JPEG at quality 50 produces ~50-150KB per preview.
- Per-client `asyncio.Queue(maxsize=100)` with `put_nowait()` drops messages for slow clients rather than blocking the worker. This is the correct backpressure pattern.

**Findings:** None remaining. The SQLite durability comment has been corrected — no longer claims crash-safety for power failures, instead documents the exact trade-off (app crash safe, power failure may lose recent commits, acceptable for job history metadata). The `_deferred_cleanup` pattern now stores strong task references, preventing memory leaks from cancelled-but-not-GC'd tasks. The dedicated `ThreadPoolExecutor(max_workers=1)` prevents the concurrent GPU access bug that would occur with FastAPI's default multi-worker pool.

### Apple Silicon Engineer

**Research context:**
- No MPS-specific concerns in the queue layer itself — GPU work is delegated to existing engine methods (generate, upscale_image, restore_faces) which already handle MPS memory management, FP32 defaults, attention upcasting, and VAE tiling.
- `run_in_executor` with the dedicated GPU thread correctly keeps PyTorch MPS work off the asyncio event loop thread. MPS operations are dispatched from a single thread, avoiding the undefined behavior that occurs when multiple threads submit MPS work concurrently.

**Findings:** None. The queue layer is correctly transparent to the GPU backend — it serializes access without modifying inference behavior. The `step_callback` uses `loop.call_soon_threadsafe()` to bridge from the GPU thread back to the event loop, which is the correct cross-thread pattern. The `_cancel_events` use `asyncio.Event` which is thread-safe for `.set()` / `.is_set()` calls from the GPU executor thread.

---

## Consensus

All three panelists agree: the job queue spec is ready to build. The architecture is clean — an asyncio.PriorityQueue feeding a single GPU worker replaces the ad-hoc inference_lock with a structured, observable system. SQLite persistence, WebSocket broadcasting, and the legacy bridge are all well-specified.

The key issues caught during the review cycle were:

1. **`REPLACE INTO` instead of `INSERT ... ON CONFLICT DO UPDATE`** — would have silently broken foreign keys and deleted+reinserted rows.
2. **`asyncio.PriorityQueue.put()` blocks indefinitely** when the queue is full — REST endpoints and the legacy bridge would have hung. Fixed with `put_nowait()` and proper rollback.
3. **Dedicated GPU executor missing** — FastAPI's default thread pool could have allowed concurrent GPU access, causing MPS crashes or corrupted outputs.
4. **Fire-and-forget tasks garbage collected** — `asyncio.create_task()` without storing the reference could silently drop cleanup tasks.
5. **Misleading SQLite durability claim** — `synchronous=NORMAL` is not crash-safe on power failure. Comment corrected.

All were resolved cleanly without architectural changes.

**Verdict: PASS**

---

## What Changed Along the Way

### Round 1 Fixes

1. **`REPLACE INTO` breaks foreign keys (Major).** SQLite's `REPLACE INTO` deletes the existing row then inserts a new one. This would break foreign keys, fire DELETE triggers, and change ROWIDs. Fixed to use `INSERT ... ON CONFLICT(id) DO UPDATE SET ...` which is a true upsert — updates in place, preserving the row identity.

2. **Base64 preview broadcast on every step (Major).** Broadcasting a ~100KB base64 JPEG to all connected clients on every step (25-50 per generation) wastes bandwidth and can back up slow clients. Added `PREVIEW_BROADCAST_INTERVAL = 5` — previews are only encoded and broadcast every 5th step and the final step, reducing volume by ~80%.

3. **Default thread pool allows concurrent GPU access (Minor).** FastAPI's default `ThreadPoolExecutor` has ~5 workers. If the queue worker and a legacy endpoint both call `run_in_executor(None, ...)`, two GPU jobs could run concurrently on MPS, causing crashes. Added a dedicated `ThreadPoolExecutor(max_workers=1, thread_name_prefix="gpu")` used for all GPU work.

### Round 2 Fixes

4. **Shutdown sentinel tuple mismatch (Major).** The shutdown sentinel was `(-1, None)` but the worker loop unpacks 3 elements: `priority, created_at, job_id = await self._queue.get()`. This would raise `ValueError: not enough values to unpack`. Fixed sentinel to `(-1, "", None)` — a 3-tuple where `job_id is None` triggers the shutdown check.

5. **`GenerationCancelled` not imported in worker loop (Minor).** The worker catches `GenerationCancelled` but the import was missing. Added `from flopsy.engine import GenerationCancelled` inside `_worker_loop` to keep the import scoped (avoids circular imports at module level).

6. **`_jobs` dict grows unbounded (Minor).** Completed/failed/cancelled jobs remained in the in-memory `_jobs` dict forever. Added deferred cleanup: jobs are removed after 30 seconds (enough time for late WebSocket broadcasts to reference them).

### Round 3 Fixes

7. **`recover_crashed_jobs` didn't recover queued jobs (Minor).** Only 'running' jobs were marked failed on restart. But 'queued' jobs also can't survive a restart (the in-memory asyncio.Queue is gone). Fixed SQL WHERE clause to `WHERE status IN ('running', 'queued')`.

8. **`delete_old_jobs` SQL syntax error (Minor).** Used `datetime('now', '-30 days')` which requires SQLite's date functions to parse ISO 8601 timestamps correctly. Replaced with Python-side `timedelta` computation to produce the cutoff ISO string, then a simple `<` comparison in SQL.

9. **`async def` on sync SQLite methods (Minor).** `JobStore` methods like `save_job`, `recover_crashed_jobs`, `get_recent_jobs` were marked `async def` but contained only synchronous SQLite calls. This is misleading — callers would `await` them but get no actual async benefit. Changed all to plain `def` and removed `await` from all call sites.

### Round 4 Fixes

10. **`get_history` still async (Minor).** Missed in the Round 3 sync conversion — `get_history` still used `async def` and the `get_queue_history` endpoint still `await`ed it. Fixed both to sync.

11. **Queue-full blocks indefinitely (Major).** `asyncio.PriorityQueue.put()` blocks when the queue is at maxsize (50). The REST endpoint and legacy bridge would both hang. Fixed `submit()` to use `put_nowait()` with rollback on `QueueFull` (remove from `_jobs`, mark failed in SQLite, raise `ValueError`). REST endpoint catches with `HTTPException(503)`. Legacy bridge catches and sends an error WebSocket message.

12. **Per-type param validation at submission (Suggestion).** `SubmitJobRequest` validates `type` and `priority` but not `params` contents. Invalid params are caught at execution time. Added as a Known Limitation with rationale for deferring (decoupling queue layer from domain models).

### Round 5 Fixes

13. **Fire-and-forget tasks garbage collected (Minor).** `asyncio.create_task(_deferred_cleanup(job_id))` without storing the task reference allows Python's GC to collect the task before it runs (the event loop holds only weak references). Added `_background_tasks: set[asyncio.Task]` to `QueueManager`, storing each task and removing via `add_done_callback(discard)`.

14. **Misleading SQLite durability claim (Minor).** The comment said `synchronous=NORMAL` is "still crash-safe with WAL". This is only true for app crashes (journal recovery works). Power failures can lose committed transactions since the last checkpoint. Fixed the comment to accurately document the trade-off and note that this is acceptable for job history metadata.

15. **Legacy bridge queue-full test case missing (Suggestion).** Added `- [ ] Legacy bridge returns error when queue is full (not hang)` to the testing checklist.
