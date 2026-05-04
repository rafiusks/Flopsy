import { useEffect, useState } from "react";
import { modelClient } from "../lib/apiClients/modelClient";

export function useChatModelReadme(modelId: string) {
  const [readme, setReadme] = useState<string | null>(null);

  useEffect(() => {
    setReadme(null);

    if (!modelId) return;

    let cancelled = false;

    modelClient
      .getModelReadme(modelId, "huggingface")
      .then((response) => {
        if (!cancelled && response.readme) setReadme(response.readme);
      })
      .catch(() => {
        /* README is optional */
      });

    return () => {
      cancelled = true;
    };
  }, [modelId]);

  return readme;
}
