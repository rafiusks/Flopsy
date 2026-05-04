import type { DownloadTask } from "./apiTypes";

export const DOWNLOAD_POLL_INTERVAL_MS = 2000;

export function downloadSnapshot(list: DownloadTask[]): string {
  return list
    .map((task) => [
      task.model_id,
      task.status,
      task.progress,
      task.downloaded_mb,
      task.total_mb,
      task.speed_mbps,
    ].join(":"))
    .join("|");
}

export function isActiveDownload(task: DownloadTask): boolean {
  return task.status === "downloading" || task.status === "queued";
}

export function isGgufDownload(task: DownloadTask): boolean {
  return task.model_id.length === 36;
}

// GGUF chat downloads are keyed on a UUID (36 chars); image-model downloads
// use the repo id. This lets consumers filter to the "badge-worthy" active
// GGUF tasks without copy-pasting the predicate.
export function isActiveGgufDownload(task: DownloadTask): boolean {
  return isGgufDownload(task) && isActiveDownload(task);
}
