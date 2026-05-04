import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { chatClient } from "../lib/apiClients/chatClient";
import type { DownloadTask, GGUFFile } from "../lib/apiTypes";
import { useChatModelReadme } from "./useChatModelReadme";
import { useDownloads } from "./useDownloads";

const TERMINAL_DOWNLOAD_STATUSES = new Set(["completed", "failed", "cancelled"]);

export function useChatModelDetail(modelId: string) {
  const [files, setFiles] = useState<GGUFFile[] | null>(null);
  const [filesError, setFilesError] = useState<string | null>(null);
  const [filesLoading, setFilesLoading] = useState(true);
  const [downloading, setDownloading] = useState<Set<string>>(new Set());
  const mountedRef = useRef(true);
  const readme = useChatModelReadme(modelId);
  const { tasks: allDownloads } = useDownloads();

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const downloadProgress = useMemo(() => {
    const map = new Map<string, DownloadTask>();
    for (const task of allDownloads) {
      if (downloading.has(task.model_name)) map.set(task.model_name, task);
    }
    return map;
  }, [allDownloads, downloading]);

  const fetchFiles = useCallback(async (options: { showLoading: boolean } = { showLoading: true }) => {
    if (!modelId) {
      setFiles([]);
      setFilesLoading(false);
      return;
    }

    if (options.showLoading) {
      setFilesLoading(true);
      setFilesError(null);
    }

    try {
      const response = await chatClient.getGGUFFiles(modelId);
      if (!mountedRef.current) return;
      setFiles(response.files);
      setFilesError(null);
    } catch {
      if (!mountedRef.current) return;
      if (options.showLoading) setFilesError("Failed to list files");
    } finally {
      if (mountedRef.current && options.showLoading) setFilesLoading(false);
    }
  }, [modelId]);

  useEffect(() => {
    setFiles(null);
    setFilesError(null);
    setFilesLoading(true);
    setDownloading(new Set());
    void fetchFiles({ showLoading: true });
  }, [fetchFiles]);

  useEffect(() => {
    if (downloading.size === 0) return;
    const allDone = [...downloading].every((filename) => {
      const task = downloadProgress.get(filename);
      return task !== undefined && TERMINAL_DOWNLOAD_STATUSES.has(task.status);
    });
    if (!allDone) return;

    setDownloading(new Set());
    void fetchFiles({ showLoading: false });
  }, [downloadProgress, downloading, fetchFiles]);

  const downloadFile = useCallback(async (filename: string) => {
    setDownloading((current) => new Set(current).add(filename));
    try {
      await chatClient.download(modelId, filename);
    } catch {
      if (!mountedRef.current) return;
      setDownloading((current) => {
        const next = new Set(current);
        next.delete(filename);
        return next;
      });
    }
  }, [modelId]);

  const downloadedFile = useMemo(
    () => files?.find((file) => file.status === "downloaded"),
    [files],
  );

  return {
    files,
    filesError,
    filesLoading,
    readme,
    downloading,
    downloadProgress,
    downloadedFile,
    downloadFile,
    retryFiles: fetchFiles,
  };
}
