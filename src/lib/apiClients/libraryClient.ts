import { request } from "../apiRequest";
import type {
  ImportResult,
  LibraryFile,
  RenameResult,
  SavedPrompt,
  SavedPromptCreateRequest,
  SavedPromptListResponse,
  Variable,
  VariableCreateRequest,
  VariableListResponse,
  VariableUpdateRequest,
} from "../apiTypes";

export const libraryClient = {
  variables: {
    list: (): Promise<VariableListResponse> =>
      request("/api/library/variables"),
    create: (body: VariableCreateRequest): Promise<Variable> =>
      request("/api/library/variables", {
        method: "POST",
        body: JSON.stringify(body),
      }),
    update: (id: string, body: VariableUpdateRequest): Promise<Variable> =>
      request(`/api/library/variables/${id}`, {
        method: "PATCH",
        body: JSON.stringify(body),
      }),
    delete: (id: string): Promise<void> =>
      request(`/api/library/variables/${id}`, { method: "DELETE" }),
    rename: (id: string, newName: string, cascade = true): Promise<RenameResult> =>
      request(`/api/library/variables/${id}/rename`, {
        method: "POST",
        body: JSON.stringify({ new_name: newName, cascade }),
      }),
  },
  prompts: {
    list: (): Promise<SavedPromptListResponse> =>
      request("/api/library/prompts"),
    create: (body: SavedPromptCreateRequest): Promise<SavedPrompt> =>
      request("/api/library/prompts", {
        method: "POST",
        body: JSON.stringify(body),
      }),
    update: (id: string, body: Partial<SavedPromptCreateRequest>): Promise<SavedPrompt> =>
      request(`/api/library/prompts/${id}`, {
        method: "PATCH",
        body: JSON.stringify(body),
      }),
    delete: (id: string): Promise<void> =>
      request(`/api/library/prompts/${id}`, { method: "DELETE" }),
  },
  export: (): Promise<LibraryFile> =>
    request("/api/library/export"),
  import: (mode: "replace" | "merge", data: unknown): Promise<ImportResult> =>
    request("/api/library/import", {
      method: "POST",
      body: JSON.stringify({ mode, data }),
    }),
};
