import { useEffect } from "react";
import { useModelCatalog } from "./useModelCatalog";

export function useModelDiskUsage() {
  const { diskUsage, diskUsageError, refreshDiskUsage } = useModelCatalog();

  useEffect(() => {
    void refreshDiskUsage();
  }, [refreshDiskUsage]);

  return {
    diskUsage,
    error: diskUsageError,
    refresh: refreshDiskUsage,
  };
}
