import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { QueueJob } from "../lib/apiTypes";
import { queueClient } from "../lib/apiClients/queueClient";
import { WS_BASE_URL } from "../lib/apiRequest";
import { useReconnectingWebSocket } from "./useReconnectingWebSocket";

const WS_URL = `${WS_BASE_URL}/ws/queue`;
const TERMINAL_DISPLAY_MS = 5000;

export type { QueueJob } from "../lib/apiTypes";

interface QueueEvent {
  event: string;
  job?: QueueJob;
  jobs?: QueueJob[];
}

export function useJobQueue() {
  const [jobs, setJobs] = useState<QueueJob[]>([]);
  const [lastCompletedJob, setLastCompletedJob] = useState<QueueJob | null>(null);
  const [lastFailedJob, setLastFailedJob] = useState<QueueJob | null>(null);
  const removalTimeouts = useRef<Set<ReturnType<typeof setTimeout>>>(new Set());

  const onMessage = useCallback((msg: QueueEvent) => {
    if (msg.event === "queue_snapshot" && msg.jobs) {
      setJobs(msg.jobs);
      return;
    }
    if (!msg.job) return;
    const updatedJob = msg.job;

    setJobs((prev) => {
      const idx = prev.findIndex((j) => j.id === updatedJob.id);

      if (msg.event === "queued") {
        return idx >= 0 ? prev : [...prev, updatedJob];
      }
      if (idx < 0) return prev;

      const next = [...prev];
      next[idx] = updatedJob;

      if (updatedJob.status === "completed") {
        setLastCompletedJob(updatedJob);
      }
      if (updatedJob.status === "failed") {
        setLastFailedJob(updatedJob);
      }

      // Track timeouts so unmount can clear them (setState-after-unmount).
      if (["completed", "failed", "cancelled"].includes(updatedJob.status)) {
        const timeout = setTimeout(() => {
          removalTimeouts.current.delete(timeout);
          setJobs((curr) => curr.filter((j) => j.id !== updatedJob.id));
        }, TERMINAL_DISPLAY_MS);
        removalTimeouts.current.add(timeout);
      }

      return next;
    });
  }, []);

  const { wsRef, connected } = useReconnectingWebSocket<QueueEvent>(WS_URL, onMessage);

  useEffect(() => {
    return () => {
      removalTimeouts.current.forEach(clearTimeout);
      removalTimeouts.current.clear();
    };
  }, []);

  const submitJob = useCallback(
    async (
      type: QueueJob["type"],
      params: Record<string, unknown>,
      priority: number = 10,
    ): Promise<{ job_id: string; position: number }> => {
      return queueClient.submitJob(type, params, priority);
    },
    [],
  );

  const cancelJob = useCallback(
    (jobId: string) => {
      if (wsRef.current?.readyState === WebSocket.OPEN) {
        wsRef.current.send(JSON.stringify({ type: "cancel", job_id: jobId }));
      }
    },
    [wsRef],
  );

  const activeJobs = useMemo(
    () => jobs.filter((j) => j.status === "queued" || j.status === "running"),
    [jobs],
  );
  const runningJob = useMemo(
    () => jobs.find((j) => j.status === "running") ?? null,
    [jobs],
  );

  return {
    jobs,
    activeJobs,
    runningJob,
    connected,
    submitJob,
    cancelJob,
    lastCompleted: lastCompletedJob,
    lastFailed: lastFailedJob,
  };
}
