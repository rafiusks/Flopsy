import { useEffect, useState } from "react";
import type { ExampleImage } from "../lib/apiTypes";
import { useModelCatalog } from "./useModelCatalog";

interface UseModelDetailContentArgs {
  modelId: string;
  source: string;
}

export function useModelDetailContent({
  modelId,
  source,
}: UseModelDetailContentArgs) {
  const { getModelReadme, getModelExamples } = useModelCatalog();
  const [readme, setReadme] = useState<string | null>(null);
  const [examples, setExamples] = useState<ExampleImage[]>([]);

  useEffect(() => {
    setReadme(null);
    setExamples([]);

    if (!modelId) return;

    let cancelled = false;

    getModelReadme(modelId, source)
      .then((nextReadme) => {
        if (!cancelled) setReadme(nextReadme);
      })
      .catch(() => {
        /* hide silently */
      });

    getModelExamples(modelId, source)
      .then((nextExamples) => {
        if (!cancelled) setExamples(nextExamples);
      })
      .catch(() => {
        /* hide silently */
      });

    return () => {
      cancelled = true;
    };
  }, [getModelExamples, getModelReadme, modelId, source]);

  return { readme, examples };
}
