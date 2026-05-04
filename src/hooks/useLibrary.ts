import { useCallback, useEffect, useOptimistic, useState, useTransition } from "react";
import type {
  Variable,
  VariableCreateRequest,
  VariableUpdateRequest,
  RenameResult,
  SavedPrompt,
  SavedPromptCreateRequest,
} from "../lib/apiTypes";
import { libraryClient } from "../lib/apiClients/libraryClient";

type VariableAction =
  | { type: "create"; variable: Variable }
  | { type: "update"; variable: Variable }
  | { type: "delete"; id: string };

function variablesReducer(state: Variable[], action: VariableAction): Variable[] {
  switch (action.type) {
    case "create":
      return [...state, action.variable];
    case "update":
      return state.map((v) => (v.id === action.variable.id ? action.variable : v));
    case "delete":
      return state.filter((v) => v.id !== action.id);
  }
}

type PromptAction =
  | { type: "create"; prompt: SavedPrompt }
  | { type: "update"; prompt: SavedPrompt }
  | { type: "delete"; id: string };

function promptsReducer(state: SavedPrompt[], action: PromptAction): SavedPrompt[] {
  switch (action.type) {
    case "create":
      return [...state, action.prompt];
    case "update":
      return state.map((p) => (p.id === action.prompt.id ? action.prompt : p));
    case "delete":
      return state.filter((p) => p.id !== action.id);
  }
}

export function useLibrary() {
  const [variables, setVariables] = useState<Variable[]>([]);
  const [prompts, setPrompts] = useState<SavedPrompt[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [optimisticVariables, applyOptimisticVariable] = useOptimistic(
    variables,
    variablesReducer,
  );
  const [optimisticPrompts, applyOptimisticPrompt] = useOptimistic(
    prompts,
    promptsReducer,
  );
  const [, startTx] = useTransition();

  const refetch = useCallback(async () => {
    try {
      const [varsRes, promptsRes] = await Promise.all([
        libraryClient.variables.list(),
        libraryClient.prompts.list(),
      ]);
      setVariables(varsRes.variables);
      setPrompts(promptsRes.prompts);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refetch();
  }, [refetch]);

  const createVariable = useCallback(
    (body: VariableCreateRequest) =>
      new Promise<Variable>((resolve, reject) => {
        startTx(async () => {
          const now = Math.floor(Date.now() / 1000);
          const temp: Variable = {
            id: `tmp_${Date.now()}`,
            name: body.name,
            values: body.values,
            created_at: now,
            updated_at: now,
          };
          applyOptimisticVariable({ type: "create", variable: temp });
          try {
            const real = await libraryClient.variables.create(body);
            setVariables((prev) => [...prev, real]);
            resolve(real);
          } catch (e) {
            await refetch();
            reject(e);
          }
        });
      }),
    [applyOptimisticVariable, refetch],
  );

  const updateVariable = useCallback(
    (id: string, body: VariableUpdateRequest) =>
      new Promise<Variable>((resolve, reject) => {
        startTx(async () => {
          const existing = variables.find((v) => v.id === id);
          if (!existing) {
            reject(new Error(`Variable ${id} not found`));
            return;
          }
          const temp: Variable = {
            ...existing,
            ...body,
            updated_at: Math.floor(Date.now() / 1000),
          };
          applyOptimisticVariable({ type: "update", variable: temp });
          try {
            const real = await libraryClient.variables.update(id, body);
            setVariables((prev) => prev.map((v) => (v.id === id ? real : v)));
            resolve(real);
          } catch (e) {
            await refetch();
            reject(e);
          }
        });
      }),
    [applyOptimisticVariable, refetch, variables],
  );

  const renameVariable = useCallback(
    (id: string, newName: string, cascade = true) =>
      new Promise<RenameResult>((resolve, reject) => {
        startTx(async () => {
          const existing = variables.find((v) => v.id === id);
          if (!existing) {
            reject(new Error(`Variable ${id} not found`));
            return;
          }
          applyOptimisticVariable({
            type: "update",
            variable: { ...existing, name: newName, updated_at: Math.floor(Date.now() / 1000) },
          });
          try {
            const result = await libraryClient.variables.rename(id, newName, cascade);
            setVariables((prev) =>
              prev.map((v) => (v.id === id ? { ...v, name: newName, updated_at: Math.floor(Date.now() / 1000) } : v)),
            );
            // Cascade may have rewritten $refs in saved prompts — refetch only prompts
            if (cascade && result.updated_prompt_ids.length > 0) {
              const res = await libraryClient.prompts.list();
              setPrompts(res.prompts);
            }
            resolve(result);
          } catch (e) {
            await refetch();
            reject(e);
          }
        });
      }),
    [applyOptimisticVariable, refetch, variables],
  );

  const deleteVariable = useCallback(
    (id: string) =>
      new Promise<void>((resolve, reject) => {
        startTx(async () => {
          applyOptimisticVariable({ type: "delete", id });
          try {
            await libraryClient.variables.delete(id);
            setVariables((prev) => prev.filter((v) => v.id !== id));
            resolve();
          } catch (e) {
            await refetch();
            reject(e);
          }
        });
      }),
    [applyOptimisticVariable, refetch],
  );

  const createPrompt = useCallback(
    (body: SavedPromptCreateRequest) =>
      new Promise<SavedPrompt>((resolve, reject) => {
        startTx(async () => {
          const now = Math.floor(Date.now() / 1000);
          const temp: SavedPrompt = {
            id: `tmp_${Date.now()}`,
            ...body,
            created_at: now,
            updated_at: now,
          };
          applyOptimisticPrompt({ type: "create", prompt: temp });
          try {
            const real = await libraryClient.prompts.create(body);
            setPrompts((prev) => [...prev, real]);
            resolve(real);
          } catch (e) {
            await refetch();
            reject(e);
          }
        });
      }),
    [applyOptimisticPrompt, refetch],
  );

  const updatePrompt = useCallback(
    (id: string, body: Partial<SavedPromptCreateRequest>) =>
      new Promise<SavedPrompt>((resolve, reject) => {
        startTx(async () => {
          const existing = prompts.find((p) => p.id === id);
          if (!existing) {
            reject(new Error(`Saved prompt ${id} not found`));
            return;
          }
          const temp: SavedPrompt = {
            ...existing,
            ...body,
            updated_at: Math.floor(Date.now() / 1000),
          };
          applyOptimisticPrompt({ type: "update", prompt: temp });
          try {
            const real = await libraryClient.prompts.update(id, body);
            setPrompts((prev) => prev.map((p) => (p.id === id ? real : p)));
            resolve(real);
          } catch (e) {
            await refetch();
            reject(e);
          }
        });
      }),
    [applyOptimisticPrompt, refetch, prompts],
  );

  const deletePrompt = useCallback(
    (id: string) =>
      new Promise<void>((resolve, reject) => {
        startTx(async () => {
          applyOptimisticPrompt({ type: "delete", id });
          try {
            await libraryClient.prompts.delete(id);
            setPrompts((prev) => prev.filter((p) => p.id !== id));
            resolve();
          } catch (e) {
            await refetch();
            reject(e);
          }
        });
      }),
    [applyOptimisticPrompt, refetch],
  );

  return {
    variables: optimisticVariables,
    prompts: optimisticPrompts,
    loading,
    error,
    refetch,
    createVariable,
    updateVariable,
    renameVariable,
    deleteVariable,
    createPrompt,
    updatePrompt,
    deletePrompt,
  };
}
