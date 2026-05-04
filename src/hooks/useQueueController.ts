import { useCallback, useMemo, useState } from "react";
import { isActiveGgufDownload, useDownloads } from "./useDownloads";
import { useJobQueue } from "./useJobQueue";

export function useQueueController() {
  const jobQueue = useJobQueue();
  const { tasks: downloadTasks } = useDownloads();
  const [queueOpen, setQueueOpen] = useState(false);

  const ggufDownloadCount = useMemo(
    () => downloadTasks.filter(isActiveGgufDownload).length,
    [downloadTasks],
  );

  const toggleQueue = useCallback(() => {
    setQueueOpen((open) => !open);
  }, []);

  const closeQueue = useCallback(() => {
    setQueueOpen(false);
  }, []);

  return {
    ...jobQueue,
    queueOpen,
    queueCount: jobQueue.activeJobs.length + ggufDownloadCount,
    toggleQueue,
    closeQueue,
  };
}
