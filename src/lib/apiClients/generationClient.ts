import { request } from "../apiRequest";
import type { GenerateRequest, GenerateResponse } from "../apiTypes";

export const generationClient = {
  generate: (req: GenerateRequest) =>
    request<GenerateResponse>("/api/generate", {
      method: "POST",
      body: JSON.stringify(req),
    }),
};
