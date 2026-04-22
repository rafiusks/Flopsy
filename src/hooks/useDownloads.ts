import { useEffect, useState, useCallback } from "react";
import { api, DownloadTask } from "../lib/api";

// Single shared poller for /api/downloads. Any component that needs the
// live task list subscribes via useDownloads(); one interval serves them all,
// pauses while the document is hidden, and skips redundant renders when the
// task list hasn't changed.

const POLL_INTERVAL_MS = 2000;

let _tasks: DownloadTask[] = [];
let _snapshot = "";
const _subscribers = new Set<(t: DownloadTask[]) => void>();
let _timer: ReturnType<typeof setInterval> | null = null;
let _visibilityAttached = false;

function makeSnapshot(list: DownloadTask[]): string {
  return list.map((d) => `${d.model_id}:${d.status}:${d.progress}`).join("|");
}

async function pollOnce(): Promise<void> {
  if (typeof document !== "undefined" && document.hidden) return;
  try {
    const list = await api.getDownloads();
    const snap = makeSnapshot(list);
    if (snap === _snapshot) return;
    _snapshot = snap;
    _tasks = list;
    _subscribers.forEach((cb) => cb(list));
  } catch {
    /* ignore poll errors */
  }
}

function handleVisibility(): void {
  if (!document.hidden) pollOnce();
}

function startPolling(): void {
  if (_timer) return;
  pollOnce();
  _timer = setInterval(pollOnce, POLL_INTERVAL_MS);
  if (!_visibilityAttached) {
    document.addEventListener("visibilitychange", handleVisibility);
    _visibilityAttached = true;
  }
}

function stopPolling(): void {
  if (_timer !== null) {
    clearInterval(_timer);
    _timer = null;
  }
  if (_visibilityAttached) {
    document.removeEventListener("visibilitychange", handleVisibility);
    _visibilityAttached = false;
  }
}

// GGUF chat downloads are keyed on a UUID (36 chars); image-model downloads
// use the repo id. This lets consumers filter to the "badge-worthy" active
// GGUF tasks without copy-pasting the predicate.
export function isActiveGgufDownload(t: DownloadTask): boolean {
  return t.model_id.length === 36 && (t.status === "downloading" || t.status === "queued");
}

export function useDownloads(): {
  tasks: DownloadTask[];
  refresh: () => Promise<void>;
} {
  const [tasks, setTasks] = useState<DownloadTask[]>(_tasks);
  useEffect(() => {
    _subscribers.add(setTasks);
    setTasks(_tasks);
    if (_subscribers.size === 1) startPolling();
    return () => {
      _subscribers.delete(setTasks);
      if (_subscribers.size === 0) stopPolling();
    };
  }, []);
  const refresh = useCallback(() => pollOnce(), []);
  return { tasks, refresh };
}
