import { useCallback, useMemo, useState } from "react";
import { isActiveDownload, useDownloads } from "./useDownloads";
import { useJobQueue } from "./useJobQueue";

export function useQueueController() {
  const jobQueue = useJobQueue();
  const { tasks: downloadTasks } = useDownloads();
  const [queueOpen, setQueueOpen] = useState(false);

  const activeDownloadCount = useMemo(
    () => downloadTasks.filter(isActiveDownload).length,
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
    queueCount: jobQueue.activeJobs.length + activeDownloadCount,
    toggleQueue,
    closeQueue,
  };
}
