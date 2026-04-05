import { useState, useEffect, useCallback, useRef } from "react";

const WS_URL = "ws://localhost:18423/ws/queue";

export interface QueueJob {
  id: string;
  type: "generate" | "upscale" | "face_restore" | "enhance";
  status: "queued" | "running" | "completed" | "failed" | "cancelled";
  params: Record<string, unknown>;
  result: Record<string, unknown> | null;
  error: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  current_step: number;
  total_steps: number;
  preview_b64: string | null;
  priority: number;
  time_seconds: number | null;
}

interface QueueEvent {
  event: string;
  job?: QueueJob;
  jobs?: QueueJob[];
}

export function useJobQueue() {
  const [jobs, setJobs] = useState<QueueJob[]>([]);
  const [connected, setConnected] = useState(false);
  const wsRef = useRef<WebSocket | null>(null);
  const reconnectRef = useRef<ReturnType<typeof setTimeout>>(undefined);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;

    const connect = () => {
      if (!mountedRef.current) return;
      const ws = new WebSocket(WS_URL);
      wsRef.current = ws;

      ws.onopen = () => {
        if (mountedRef.current) setConnected(true);
      };
      ws.onclose = () => {
        if (!mountedRef.current) return;
        setConnected(false);
        reconnectRef.current = setTimeout(connect, 2000);
      };

      ws.onmessage = (event) => {
        const msg: QueueEvent = JSON.parse(event.data);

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

          // Remove terminal jobs after display period
          if (["completed", "failed", "cancelled"].includes(updatedJob.status)) {
            setTimeout(() => {
              setJobs((curr) => curr.filter((j) => j.id !== updatedJob.id));
            }, 5000);
          }

          return next;
        });
      };
    };

    connect();
    return () => {
      mountedRef.current = false;
      clearTimeout(reconnectRef.current);
      wsRef.current?.close();
    };
  }, []);

  const submitJob = useCallback(
    async (
      type: QueueJob["type"],
      params: Record<string, unknown>,
      priority: number = 10,
    ): Promise<{ job_id: string; position: number }> => {
      const res = await fetch("http://localhost:18423/api/queue/submit", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ type, params, priority }),
      });
      if (!res.ok) {
        const detail = await res.json().catch(() => ({}));
        throw new Error(detail.detail ?? `Submit failed: ${res.status}`);
      }
      return res.json();
    },
    [],
  );

  const cancelJob = useCallback((jobId: string) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "cancel", job_id: jobId }));
    }
  }, []);

  const activeJobs = jobs.filter(
    (j) => j.status === "queued" || j.status === "running",
  );
  const runningJob = jobs.find((j) => j.status === "running") ?? null;
  const queuedCount = jobs.filter((j) => j.status === "queued").length;

  // Track last completed job for gallery refresh triggers
  const lastCompleted = jobs.find(
    (j) => j.status === "completed",
  ) ?? null;

  return {
    jobs,
    activeJobs,
    runningJob,
    queuedCount,
    connected,
    submitJob,
    cancelJob,
    lastCompleted,
  };
}
