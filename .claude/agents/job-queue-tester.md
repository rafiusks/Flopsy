# Job Queue Smoke Test Agent

Smoke-tests the job queue system after changes to queue, persistence, or server endpoints. Catches serialization bugs, crash recovery issues, and WebSocket broadcasting problems.

## When to Use

- After modifying `job_queue.py`, `job_store.py`, or queue-related code in `server.py`
- After changing how GPU work is dispatched (executor, worker loop)
- Before committing changes that touch the queue system

## Test Sequence

Run with the backend already running on :18423.

### 1. Queue Submit + Completion

```bash
# Submit a fast generate job and verify it completes
JOB_ID=$(curl -s -X POST http://127.0.0.1:18423/api/queue/submit \
  -H "Content-Type: application/json" \
  -d '{"type":"generate","params":{"model_id":"Lykon/dreamshaper-8","prompt":"test","width":512,"height":512,"steps":3,"guidance_scale":7.5}}' \
  | python3 -c "import sys,json; print(json.load(sys.stdin)['job_id'])")
echo "[OK] Job submitted: $JOB_ID"

# Wait and check completion
sleep 20
STATUS=$(curl -s "http://127.0.0.1:18423/api/queue/$JOB_ID" | python3 -c "import sys,json; print(json.load(sys.stdin)['job']['status'])")
echo "Status: $STATUS"
[ "$STATUS" = "completed" ] && echo "[OK] Job completed" || echo "[FAIL] Expected completed, got $STATUS"
```

### 2. Param Validation

```bash
# Missing required param should return 400
CODE=$(curl -s -o /dev/null -w "%{http_code}" -X POST http://127.0.0.1:18423/api/queue/submit \
  -H "Content-Type: application/json" \
  -d '{"type":"generate","params":{}}')
[ "$CODE" = "400" ] && echo "[OK] Missing params rejected (400)" || echo "[FAIL] Expected 400, got $CODE"

# Invalid job type should return 422
CODE=$(curl -s -o /dev/null -w "%{http_code}" -X POST http://127.0.0.1:18423/api/queue/submit \
  -H "Content-Type: application/json" \
  -d '{"type":"invalid","params":{}}')
[ "$CODE" = "422" ] && echo "[OK] Invalid type rejected (422)" || echo "[FAIL] Expected 422, got $CODE"
```

### 3. Queue Snapshot + History

```bash
# Queue should be empty (no active jobs)
ACTIVE=$(curl -s http://127.0.0.1:18423/api/queue | python3 -c "import sys,json; print(len(json.load(sys.stdin)['jobs']))")
echo "Active jobs: $ACTIVE"
[ "$ACTIVE" = "0" ] && echo "[OK] Queue empty" || echo "[INFO] $ACTIVE active jobs"

# History should have at least one job
HISTORY=$(curl -s "http://127.0.0.1:18423/api/queue/history?limit=1" | python3 -c "import sys,json; print(len(json.load(sys.stdin)['jobs']))")
[ "$HISTORY" -ge 1 ] && echo "[OK] History has entries" || echo "[FAIL] History empty"
```

### 4. Cancel Queued Job

```bash
# Submit two jobs, cancel the second while first is running
curl -s -X POST http://127.0.0.1:18423/api/queue/submit \
  -H "Content-Type: application/json" \
  -d '{"type":"generate","params":{"model_id":"Lykon/dreamshaper-8","prompt":"first","width":512,"height":512,"steps":10,"guidance_scale":7.5}}' > /dev/null

JOB2=$(curl -s -X POST http://127.0.0.1:18423/api/queue/submit \
  -H "Content-Type: application/json" \
  -d '{"type":"generate","params":{"model_id":"Lykon/dreamshaper-8","prompt":"second","width":512,"height":512,"steps":10,"guidance_scale":7.5}}' \
  | python3 -c "import sys,json; print(json.load(sys.stdin)['job_id'])")

sleep 1
CANCEL=$(curl -s -X POST "http://127.0.0.1:18423/api/queue/$JOB2/cancel" | python3 -c "import sys,json; print(json.load(sys.stdin).get('status',''))")
[ "$CANCEL" = "cancelled" ] && echo "[OK] Queued job cancelled" || echo "[FAIL] Cancel returned: $CANCEL"
```

### 5. SQLite Crash Recovery

```python
# Run from backend/ with venv activated
.venv/bin/python3 -c "
from flopsy.job_store import JobStore
from flopsy.job_queue import Job, JobType, JobStatus
from datetime import datetime, timezone

store = JobStore()
store.connect()

# Insert a fake 'running' job
job = Job(id='test_crash_recovery', type=JobType.GENERATE, status=JobStatus.RUNNING)
job.started_at = datetime.now(timezone.utc)
store.save_job(job)

# Recover should mark it failed
count = store.recover_crashed_jobs()
assert count >= 1, f'Expected >= 1 recovered, got {count}'

# Verify status
jobs = store.get_recent_jobs(limit=10)
recovered = next((j for j in jobs if j['id'] == 'test_crash_recovery'), None)
assert recovered and recovered['status'] == 'failed', f'Expected failed, got {recovered}'
print('[OK] Crash recovery works')

# Cleanup
store._conn.execute('DELETE FROM jobs WHERE id = ?', ('test_crash_recovery',))
store._conn.commit()
store.close()
"
```

### 6. WebSocket Broadcasting

```python
.venv/bin/python3 -c "
import asyncio, json, websockets

async def test_ws():
    async with websockets.connect('ws://localhost:18423/ws/queue') as ws:
        # Should receive initial snapshot
        msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=5))
        assert msg['event'] == 'queue_snapshot', f'Expected queue_snapshot, got {msg[\"event\"]}'
        print(f'[OK] WS connected, got snapshot with {len(msg[\"jobs\"])} jobs')

        # Request snapshot explicitly
        await ws.send(json.dumps({'type': 'get_queue'}))
        msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=5))
        assert msg['event'] == 'queue_snapshot'
        print('[OK] WS get_queue response received')

asyncio.run(test_ws())
"
```

## Expected Output

All lines should show `[OK]` or `[INFO]`. Any `[FAIL]` or traceback indicates a regression.
