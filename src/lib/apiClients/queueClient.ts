import { request } from "../apiRequest";
import type { CancelJobResponse, QueueResponse, SubmitJobResponse } from "../apiTypes";

export const queueClient = {
  submitJob: (type: string, params: Record<string, unknown>, priority: number = 10) =>
    request<SubmitJobResponse>("/api/queue/submit", {
      method: "POST",
      body: JSON.stringify({ type, params, priority }),
    }),
  getQueue: () =>
    request<QueueResponse>("/api/queue"),
  cancelJob: (jobId: string) =>
    request<CancelJobResponse>(`/api/queue/${encodeURIComponent(jobId)}/cancel`, {
      method: "POST",
    }),
};
