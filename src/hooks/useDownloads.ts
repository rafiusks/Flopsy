import type { DownloadTask } from "../lib/apiTypes";
import { useModelDownloads } from "./useModelCatalog";

export { isActiveGgufDownload } from "../lib/modelDownloads";

export function useDownloads(): {
  tasks: DownloadTask[];
  refresh: () => Promise<void>;
} {
  return useModelDownloads();
}
