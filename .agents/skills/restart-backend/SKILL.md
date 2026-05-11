---
name: "restart-backend"
description: "Kill the running Flopsy backend on port 18423 and start a fresh instance in the background"
---

# Restart Backend

Kill any existing backend on port 18423 and start a fresh one.

## Steps

```bash
pid="$(lsof -ti:18423 2>/dev/null)"
[ -n "$pid" ] && kill -9 $pid 2>/dev/null
sleep 1
/Users/rafael/Code/Flopsy/backend/.venv/bin/flopsy-backend
```

Run this command in the background. Then verify with:

```bash
sleep 3 && curl -s http://127.0.0.1:18423/api/health
```

If health check fails, check the background task output for errors.
