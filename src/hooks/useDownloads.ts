import type { DownloadTask } from "../lib/apiTypes";
import { useModelDownloads } from "./useModelCatalog";

export {
  isActiveDownload,
  isActiveGgufDownload,
  isGgufDownload,
} from "../lib/modelDownloads";

export function useDownloads(): {
  tasks: DownloadTask[];
  refresh: () => Promise<void>;
} {
  return useModelDownloads();
}
